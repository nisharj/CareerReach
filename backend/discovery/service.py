import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from hashlib import sha256
from urllib.parse import urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser
from uuid import uuid4

from sqlalchemy import func, select, update

from backend.discovery.fetch import PublicFetchError, fetch_public_url
from backend.discovery.models import Record, ResearchTask, Source
from backend.discovery.schemas import Filters, Search, has_sensitive_query
from backend.discovery.sources import ADAPTERS, parse_source
from backend.discovery.store import effective, now, persist, view

ACTIVE = {"pending", "running"}
MAX_TASK_SECONDS = 60
MAX_SOURCES = 100
MAX_REQUESTS = 20


def task_view(task, session=None):
    saved = 0
    if session is not None and task.results:
        saved = session.scalar(
            select(func.count()).select_from(Record)
            .where(Record.id.in_(task.results), Record.saved.is_(True))
        )
    return {
        "id": task.id,
        "status": task.status,
        "parameters": task.parameters,
        "processed": task.processed,
        "results": task.results,
        "results_saved": saved,
        "errors": task.errors,
        "created_at": task.created_at,
        "started_at": task.started_at,
        "finished_at": task.finished_at,
    }


def included(record, filters: Filters, company: dict, *, hiring=False):
    text = record["facts"]
    combined = " ".join(
        str(value) for value in (*text.values(), company.get("name", ""))
    ).casefold()
    if filters.keywords and not all(
        word.casefold() in combined for word in filters.keywords.split()
    ):
        return False
    if filters.skills and not all(skill.casefold() in combined for skill in filters.skills):
        return False
    for query, value in (
        (filters.title, text.get("title") or text.get("name")),
        (filters.location, text.get("location")),
        (filters.experience, text.get("experience")),
        (filters.employment, text.get("employment")),
        (filters.company, company.get("name")),
        (filters.industry, company.get("industry")),
        (filters.stage, company.get("stage")),
        (filters.size, company.get("size")),
    ):
        if query and query.casefold() not in (value or "").casefold():
            return False
    if filters.arrangement and text.get("arrangement") != filters.arrangement:
        return False
    if filters.fresher is not None and text.get("fresher") is not filters.fresher:
        return False
    if filters.hiring is not None and hiring is not filters.hiring:
        return False
    return not filters.published_after or (
        text.get("published") is not None
        and text["published"] >= filters.published_after.isoformat()
    )


def expanded(items):
    for item in items:
        yield item
        fields = item["facts"]
        if item["kind"] == "jobs" and fields["vacancy"] == "confirmed":
            yield {
                "kind": "opportunities",
                "key": fields["application_url"],
                "excerpt": item["excerpt"],
                "verification": item["verification"],
                "facts": {
                    "title": fields["title"],
                    "location": fields["location"],
                    "published": fields["published"],
                    "roles": [fields["title"]],
                    "category": "confirmed_vacancy",
                    "explanation": "This vacancy appears on the registered job board.",
                    "next_action": "Open the original board and review the listing.",
                },
            }


class Research:
    def __init__(self, database, *, fetch=fetch_public_url, cache_seconds=900):
        self.database = database
        self.fetch = fetch
        self.cache_seconds = cache_seconds
        self.active = {}
        self.lock = threading.Lock()
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="careerreach-research")
        self.host_next = {}
        self.robots = {}
        self.global_next = 0.0
        self.requests_left = MAX_REQUESTS
        self.task_pages = {}

    def recover(self):
        with self.database.transaction(write=True) as session:
            session.execute(
                update(ResearchTask)
                .where(ResearchTask.status.in_(ACTIVE))
                .values(status="interrupted", finished_at=now())
            )

    def close(self):
        with self.lock:
            for signal in self.active.values():
                signal.set()
        self.worker.shutdown(wait=True)

    def stop(self, ident):
        with self.lock:
            if ident in self.active:
                self.active[ident].set()

    def submit(self, search: Search):
        ids = list(dict.fromkeys(search.source_ids))
        with self.lock:
            if self.active:
                raise PublicFetchError("busy")
            with self.database.transaction(write=True) as session:
                if any(session.get(Source, ident) is None for ident in ids):
                    raise LookupError
                task = ResearchTask(
                    id=uuid4().hex,
                    status="pending",
                    parameters={**search.model_dump(mode="json"), "source_ids": ids},
                    processed=0,
                    results=[],
                    errors=[],
                    created_at=now(),
                )
                session.add(task)
                response = task_view(task)
            ident = response["id"]
            cancel = threading.Event()
            self.active[ident] = cancel
            self.worker.submit(self.run, ident, search, ids, cancel)
            return response

    def request(self, url, interval, deadline, cancel, permitted=lambda _: True):
        host = urlsplit(url).hostname
        if not host:
            raise PublicFetchError("invalid_url")
        if cancel.is_set():
            raise PublicFetchError("cancelled")
        if url in self.task_pages:
            cached = self.task_pages[url]
            if isinstance(cached, PublicFetchError):
                raise PublicFetchError(cached.code, status=cached.status)
            if not permitted(cached.url):
                raise PublicFetchError("redirect")
            return cached
        request_deadline = min(deadline, time.monotonic() + 10)

        def permit_hop(candidate):
            if (
                urlsplit(candidate).hostname != host
                or has_sensitive_query(candidate)
                or not permitted(candidate)
            ):
                return False
            if self.requests_left <= 0:
                raise PublicFetchError("request_limit")
            delay = max(self.host_next.get(host, 0), self.global_next) - time.monotonic()
            remaining = request_deadline - time.monotonic()
            if remaining <= 0 or delay >= remaining:
                raise PublicFetchError("rate_limited" if delay > 0 else "timeout")
            if (delay > 0 and cancel.wait(delay)) or cancel.is_set():
                raise PublicFetchError("cancelled")
            started = time.monotonic()
            self.host_next[host] = started + interval
            self.global_next = started + 0.25
            self.requests_left -= 1
            return True

        try:
            page = self.fetch(
                url,
                cancel=cancel,
                timeout=request_deadline - time.monotonic(),
                allow_url=permit_hop,
            )
            self.task_pages[url] = page
            return page
        except PublicFetchError as exc:
            if exc.status in {429, 503}:
                self.host_next[host] = time.monotonic() + retry_delay(exc.retry_after)
                self.task_pages[url] = PublicFetchError("rate_limited")
                raise PublicFetchError("rate_limited") from None
            self.task_pages[url] = PublicFetchError(exc.code, status=exc.status)
            raise

    def check_robots(self, url, interval, deadline, cancel):
        parts = urlsplit(url)
        origin = (parts.scheme, parts.netloc)
        cached = self.robots.get(origin)
        if not cached or cached[0] < time.monotonic():
            parser = RobotFileParser()
            root = urlunsplit((*origin, "/robots.txt", "", ""))
            try:
                page = self.request(
                    root, interval, deadline, cancel, lambda candidate: candidate == root
                )
                if page.url != root:
                    raise PublicFetchError("robots")
                parser.parse(page.body.decode("utf-8", errors="replace").splitlines())
            except PublicFetchError as exc:
                if exc.status == 404:
                    parser.parse([])
                elif exc.code in {"cancelled", "timeout", "rate_limited", "request_limit"}:
                    raise
                else:
                    raise PublicFetchError("robots") from None
            self.robots[origin] = (time.monotonic() + 1800, parser)
        elif cached:
            parser = cached[1]
        delay = parser.crawl_delay("CareerReach") or 0
        rate = parser.request_rate("CareerReach")
        if rate and rate.requests:
            delay = max(delay, rate.seconds / rate.requests)
        if not parser.can_fetch("CareerReach", url):
            raise PublicFetchError("robots")
        return max(interval, delay), lambda candidate: parser.can_fetch("CareerReach", candidate)

    def retrieve(self, source, company, refresh, deadline, cancel):
        if source["cached"] is not None and not refresh and source["last_fetched_at"]:
            age = datetime.now(UTC) - datetime.fromisoformat(source["last_fetched_at"])
            if age.total_seconds() < self.cache_seconds:
                return (
                    source["cached"],
                    source["resolved_url"],
                    source["fingerprint"],
                    source["last_fetched_at"],
                )
        kind, url = source["kind"], source["url"]
        interval = ADAPTERS[kind].interval

        def permitted(_):
            return True

        if source["kind"] in {"company_page", "career_page", "public_feed"}:
            robots_interval, permitted = self.check_robots(url, interval, deadline, cancel)
            if robots_interval > interval:
                host = urlsplit(url).hostname
                self.host_next[host] = max(
                    self.host_next.get(host, 0), time.monotonic() + robots_interval
                )
            interval = robots_interval
        page = self.request(url, interval, deadline, cancel, permitted)
        items = parse_source(kind, page, company)
        return items, page.url, sha256(page.body).hexdigest(), now()

    def run(self, ident, search, ids, cancel):
        deadline = time.monotonic() + MAX_TASK_SECONDS
        self.requests_left = MAX_REQUESTS
        self.task_pages.clear()
        try:
            with self.database.transaction(write=True) as session:
                task = session.get(ResearchTask, ident)
                task.status, task.started_at = "running", now()
            for source_id in ids:
                if cancel.is_set() or time.monotonic() >= deadline:
                    break
                with self.database.transaction() as session:
                    source = session.get(Source, source_id)
                    company = effective(session.get(Record, source.company_id))
                    source_data = {
                        column.name: getattr(source, column.name)
                        for column in Source.__table__.columns
                    }
                try:
                    retrieved = self.retrieve(
                        source_data, company, search.refresh, deadline, cancel
                    )
                except PublicFetchError as exc:
                    with self.database.transaction(write=True) as session:
                        task = session.get(ResearchTask, ident)
                        task.errors = [
                            *task.errors,
                            {"source_id": source_id, "code": exc.code, "message": str(exc)},
                        ]
                        task.processed += 1
                    if exc.code == "cancelled":
                        break
                    continue
                self.save_result(ident, source_id, search, company, retrieved)
        except Exception:
            with self.database.transaction(write=True) as session:
                task = session.get(ResearchTask, ident)
                task.errors = [
                    *task.errors,
                    {"code": "research_failed", "message": "The research task stopped."},
                ]
        finally:
            try:
                with self.database.transaction(write=True) as session:
                    task = session.get(ResearchTask, ident)
                    successful = task.processed - sum("source_id" in item for item in task.errors)
                    if cancel.is_set():
                        task.status = "cancelled"
                    elif task.errors or task.processed < len(ids):
                        task.status = "partial" if successful else "failed"
                        if time.monotonic() >= deadline and task.processed < len(ids):
                            task.errors = [
                                *task.errors,
                                {"code": "timeout", "message": "Research time limit reached."},
                            ]
                    else:
                        task.status = "completed"
                    task.finished_at = now()
            finally:
                self.task_pages.clear()
                with self.lock:
                    self.active.pop(ident, None)

    def save_result(self, ident, source_id, search, company, retrieved):
        items, page_url, fingerprint, fetched_at = retrieved
        with self.database.transaction(write=True) as session:
            task = session.get(ResearchTask, ident)
            source = session.get(Source, source_id)
            source.cached, source.fingerprint = items, fingerprint
            source.resolved_url, source.last_fetched_at = page_url, fetched_at
            result = list(task.results)
            for item in expanded(items):
                record = persist(
                    session,
                    source,
                    item,
                    page_url,
                    fingerprint,
                    fetched_at,
                    ADAPTERS[source.kind].method,
                )
                if (
                    not record
                    or len(result) >= search.maximum
                    or record.id in result
                    or record.irrelevant
                ):
                    continue
                if item["kind"] == search.category and included(item, search, company):
                    result.append(record.id)
            if search.category in {"companies", "startups"} and source.company_id not in result:
                company_row = session.get(Record, source.company_id)
                updated = effective(company_row)
                posts = [item["facts"] for item in items if item["kind"] == "jobs"]
                hiring = any(post["vacancy"] == "confirmed" for post in posts)
                profile = {**updated}
                if search.arrangement:
                    profile["arrangement"] = (
                        search.arrangement
                        if any(post["arrangement"] == search.arrangement for post in posts)
                        else None
                    )
                if search.fresher is not None and any(
                    post["fresher"] is search.fresher for post in posts
                ):
                    profile["fresher"] = search.fresher
                if len(result) < search.maximum and (
                    search.category == "companies" or updated.get("startup")
                ):
                    if included({"facts": profile}, search, updated, hiring=hiring):
                        result.append(company_row.id)
            task.results = result
            task.processed += 1

    def results(self, task_id):
        with self.database.transaction() as session:
            task = session.get(ResearchTask, task_id)
            if task is None:
                return None
            results = [session.get(Record, ident) for ident in task.results]
            return [view(row) for row in results if row is not None]


def retry_delay(value):
    if value:
        try:
            if value.isdecimal():
                return max(1, int(value))
            parsed = parsedate_to_datetime(value)
            return max(1, (parsed - datetime.now(UTC)).total_seconds())
        except (ValueError, OverflowError, TypeError):
            pass
    return 60
