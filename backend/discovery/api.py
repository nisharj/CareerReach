import asyncio
import json
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from starlette.concurrency import run_in_threadpool

from backend.agent.models import Context, Task
from backend.discovery.fetch import PublicFetchError
from backend.discovery.models import Evidence, Record, ResearchTask, Source
from backend.discovery.schemas import (
    Company,
    Filters,
    Identifier,
    ManualContact,
    Plan,
    PlanInput,
    RecordPatch,
    Search,
    SourceInput,
    domain,
)
from backend.discovery.service import ACTIVE, MAX_SOURCES, included, task_view
from backend.discovery.sources import ADAPTERS, source_url
from backend.discovery.store import (
    create_manual,
    effective,
    evidence_view,
    source_view,
    update_manual,
    view,
)
from backend.local_http import data, error


class Directory(Filters):
    saved: bool | None = None
    show_irrelevant: bool = False
    sort: Literal["recent", "name", "published"] = "recent"
    offset: int = Query(0, ge=0, le=100000)
    limit: int = Query(30, ge=1, le=100)
    verification: str = Query("", max_length=40)
    opportunity_category: str = Query("", max_length=40)


def missing(request):
    return error(request, 404, "not_found", "The research record or task could not be found.")


def queued(request, research, payload):
    try:
        return data(request, research.submit(payload), 202)
    except LookupError:
        return missing(request)
    except PublicFetchError as exc:
        return error(request, 409, exc.code, str(exc))


def category_at(request):
    return request.scope["path"].split("/")[3]


def router_for(research, assistant):
    router = APIRouter()
    database = research.database

    @router.get("/discovery/sources")
    def sources(request: Request):
        with database.transaction() as session:
            rows = session.scalars(select(Source).order_by(Source.title).limit(MAX_SOURCES))
            return data(
                request,
                {
                    "adapters": [adapter.manifest(kind) for kind, adapter in ADAPTERS.items()],
                    "sources": [source_view(row) for row in rows],
                },
            )

    @router.post("/discovery/sources")
    def register(request: Request, payload: SourceInput):
        with database.transaction(write=True) as session:
            company = session.get(Record, payload.company_id)
            if company is None or company.kind != "companies":
                return missing(request)
            url = source_url(payload.kind, payload.board, payload.url)
            if payload.kind in {"company_page", "career_page"} and domain(url) != domain(
                effective(company)["website"]
            ):
                return error(
                    request,
                    422,
                    "source_domain",
                    "This page must use the company's registered domain.",
                )
            existing = session.scalar(
                select(Source).where(Source.company_id == company.id, Source.url == url)
            )
            if existing is not None:
                return data(request, source_view(existing))
            if session.scalar(select(func.count()).select_from(Source)) >= MAX_SOURCES:
                return error(
                    request, 409, "source_limit", "The registered source limit has been reached."
                )
            row = Source(
                id=uuid4().hex,
                company_id=company.id,
                title=payload.title,
                kind=payload.kind,
                url=url,
            )
            session.add(row)
            return data(request, source_view(row), 201)

    @router.post("/discovery/search")
    def search(request: Request, payload: Search):
        return queued(request, research, payload)

    @router.post("/discovery/plan")
    def plan(request: Request, payload: PlanInput):
        return data(
            request, assistant.submit(None, "research_plan", payload.message, Context()), 202
        )

    @router.get("/discovery/plan/{ident}")
    def get_plan(request: Request, ident: Identifier):
        with database.transaction() as session:
            row = session.get(Task, ident)
            if row is None or row.kind != "research_plan":
                return missing(request)
            result = (
                Plan.model_validate_json(row.answer).model_dump(mode="json")
                if row.state == "completed"
                else None
            )
            return data(
                request, {"id": row.id, "status": row.state, "plan": result, "error": row.error}
            )

    @router.get("/discovery/tasks")
    def tasks(request: Request):
        with database.transaction() as session:
            result = session.scalars(
                select(ResearchTask).order_by(ResearchTask.created_at.desc()).limit(30)
            )
            return data(request, {"tasks": [task_view(task, session) for task in result]})

    def load_task(ident):
        with database.transaction() as session:
            task = session.get(ResearchTask, ident)
            return task_view(task, session) if task else None

    @router.get("/discovery/tasks/{ident}")
    def task(request: Request, ident: Identifier):
        result = load_task(ident)
        return data(request, result) if result else missing(request)

    @router.get("/discovery/tasks/{ident}/results")
    def results(request: Request, ident: Identifier):
        result = research.results(ident)
        return data(request, {"records": result}) if result is not None else missing(request)

    @router.post("/discovery/tasks/{ident}/cancel")
    def cancel(request: Request, ident: Identifier):
        result = load_task(ident)
        if result is None:
            return missing(request)
        research.stop(ident)
        return data(request, result, 202)

    @router.get("/discovery/tasks/{ident}/stream")
    async def stream(request: Request, ident: Identifier):
        if await run_in_threadpool(load_task, ident) is None:
            return missing(request)

        async def events():
            previous = None
            while not await request.is_disconnected():
                current = await run_in_threadpool(load_task, ident)
                if current is None:
                    return
                if current != previous:
                    yield f"event: research.progress\ndata: {json.dumps(current)}\n\n"
                    previous = current
                else:
                    yield ": keep-alive\n\n"
                if current["status"] not in ACTIVE:
                    return
                await asyncio.sleep(0.5)

        return StreamingResponse(events(), media_type="text/event-stream")

    @router.get("/jobs")
    @router.get("/companies")
    @router.get("/startups")
    @router.get("/contacts")
    @router.get("/opportunities")
    def directory(request: Request, filters: Annotated[Directory, Query()]):
        category = category_at(request)
        kind = "companies" if category == "startups" else category
        with database.transaction() as session:
            statement = select(Record).where(Record.kind == kind)
            if not filters.show_irrelevant:
                statement = statement.where(Record.irrelevant.is_(False))
            if filters.saved is not None:
                statement = statement.where(Record.saved.is_(filters.saved))
            result = []
            companies = {
                row.id: effective(row)
                for row in session.scalars(select(Record).where(Record.kind == "companies"))
            }
            for row in session.scalars(
                statement.order_by(
                    Record.checked_at.desc().nullslast(), Record.discovered_at.desc()
                )
            ):
                record = view(row)
                if category == "startups" and not record["startup"]:
                    continue
                if filters.verification and record["verification"] != filters.verification:
                    continue
                if (
                    filters.opportunity_category
                    and record.get("category") != filters.opportunity_category
                ):
                    continue
                company = companies[row.company_id] if row.company_id else effective(row)
                hiring = False
                if kind == "companies" and (
                    filters.hiring is not None or filters.arrangement or filters.fresher is not None
                ):
                    postings = [
                        view(item)
                        for item in session.scalars(
                            select(Record).where(
                                Record.kind == "jobs",
                                Record.company_id == row.id,
                            )
                        )
                    ]
                    hiring = any(posting["vacancy"] == "confirmed" for posting in postings)
                    if filters.arrangement and any(
                        p["arrangement"] == filters.arrangement for p in postings
                    ):
                        record["arrangement"] = filters.arrangement
                    if filters.fresher is not None and any(
                        p["fresher"] is filters.fresher for p in postings
                    ):
                        record["fresher"] = filters.fresher
                if included({"facts": record}, filters, company, hiring=hiring):
                    result.append({**record, "company_name": company["name"]})
            if filters.sort == "name":
                result.sort(key=lambda item: (item.get("name") or item.get("title")).casefold())
            elif filters.sort == "published":
                result.sort(key=lambda item: item.get("published") or "", reverse=True)
            return data(
                request,
                {
                    "records": result[filters.offset : filters.offset + filters.limit],
                    "total": len(result),
                },
            )

    @router.post("/companies")
    def add_company(request: Request, payload: Company):
        with database.transaction(write=True) as session:
            row = create_manual(
                session,
                "companies",
                None,
                payload.model_dump(mode="json", exclude_defaults=True),
                saved=True,
            )
            if row is None:
                return error(request, 409, "duplicate", "This company is already registered.")
            return data(request, view(row), 201)

    @router.post("/contacts")
    def add_contact(request: Request, payload: ManualContact):
        with database.transaction(write=True) as session:
            company = session.get(Record, payload.company_id)
            if company is None or company.kind != "companies":
                return missing(request)
            facts = payload.model_dump(
                mode="json", exclude={"company_id", "saved", "notes", "tags"}
            )
            row = create_manual(
                session,
                "contacts",
                company.id,
                facts,
                saved=payload.saved,
                notes=payload.notes,
                tags=payload.tags,
            )
            if row is None:
                return error(
                    request, 409, "duplicate", "This contact is already registered for the company."
                )
            return data(request, view(row), 201)

    @router.get("/jobs/{ident}")
    @router.get("/companies/{ident}")
    @router.get("/contacts/{ident}")
    @router.get("/opportunities/{ident}")
    def detail(request: Request, ident: Identifier):
        with database.transaction() as session:
            row = session.get(Record, ident)
            if row is None or row.kind != category_at(request):
                return missing(request)
            statements = session.execute(
                select(Evidence, Source)
                .join(Source)
                .where(
                    Evidence.record_id == ident,
                )
                .order_by(Evidence.retrieved_at.desc())
                .limit(150)
            )
            payload = {
                "record": view(row),
                "evidence": [evidence_view(item, src) for item, src in statements],
            }
            company = session.get(Record, row.company_id) if row.company_id else None
            if company:
                payload["company"] = view(company)
            if row.kind == "companies":
                payload["related"] = [
                    view(item)
                    for item in session.scalars(
                        select(Record)
                        .where(Record.company_id == row.id)
                        .order_by(Record.discovered_at.desc())
                        .limit(100)
                    )
                ]
                payload["sources"] = [
                    source_view(item)
                    for item in session.scalars(select(Source).where(Source.company_id == row.id))
                ]
            return data(request, payload)

    @router.patch("/jobs/{ident}")
    @router.patch("/companies/{ident}")
    @router.patch("/contacts/{ident}")
    @router.patch("/opportunities/{ident}")
    def edit(request: Request, ident: Identifier, payload: RecordPatch):
        with database.transaction(write=True) as session:
            row = session.get(Record, ident)
            if row is None or row.kind != category_at(request):
                return missing(request)
            if not update_manual(session, row, payload):
                return error(request, 409, "conflict", "The update conflicts with another record.")
            return data(request, view(row))

    @router.delete("/contacts/{ident}")
    def delete_contact(request: Request, ident: Identifier):
        with database.transaction(write=True) as session:
            row = session.get(Record, ident)
            if row is None or row.kind != "contacts":
                return missing(request)
            session.delete(row)
        return data(request, {"deleted": True})

    @router.post("/jobs/{ident}/refresh")
    @router.post("/companies/{ident}/research")
    def refresh(request: Request, ident: Identifier):
        category = category_at(request)
        with database.transaction() as session:
            row = session.get(Record, ident)
            if row is None or row.kind != category:
                return missing(request)
            if category == "companies":
                statement = select(Source.id).where(Source.company_id == ident)
            else:
                statement = select(Evidence.source_id).where(Evidence.record_id == ident).distinct()
            ids = list(session.scalars(statement.limit(10)))
        if not ids:
            return error(request, 409, "no_sources", "Register a public source first.")
        return queued(request, research, Search(category=category, source_ids=ids, refresh=True))

    @router.get("/research/evidence/{ident}")
    def evidence(request: Request, ident: Identifier):
        with database.transaction() as session:
            row = session.get(Evidence, ident)
            if row is None:
                return missing(request)
            return data(request, evidence_view(row, session.get(Source, row.source_id)))

    @router.get("/discovery/summary")
    def summary(request: Request):
        with database.transaction() as session:
            counts = {
                "saved_jobs": 0,
                "companies": 0,
                "saved_contacts": 0,
                "confirmed_vacancies": 0,
                "potential_opportunities": 0,
            }
            for row in session.scalars(select(Record).where(Record.irrelevant.is_(False))):
                record = view(row)
                counts["saved_jobs"] += row.kind == "jobs" and row.saved
                counts["companies"] += row.kind == "companies"
                counts["saved_contacts"] += row.kind == "contacts" and row.saved
                counts["confirmed_vacancies"] += (
                    row.kind == "jobs" and record.get("vacancy") == "confirmed"
                )
                counts["potential_opportunities"] += (
                    record.get("category") == "potential_opportunity"
                )
            recent = session.scalars(
                select(ResearchTask).order_by(ResearchTask.created_at.desc()).limit(3)
            )
            return data(request, {"counts": counts, "recent": [task_view(task) for task in recent]})

    return router
