import json
import time
from pathlib import Path

import pytest
from discovery_fixtures import BOARD, SITE, fake_fetch
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_workspace import ORIGIN, PREFIX, SECRET, bootstrap

from backend.agent.client import AgentError, AgyClient
from backend.app import create_app
from backend.config import Settings
from backend.database import Database
from backend.discovery.fetch import FetchedPage, PublicFetchError
from backend.discovery.models import ResearchTask
from backend.discovery.schemas import Plan, SourceInput
from backend.discovery.service import Research, retry_delay
from backend.discovery.sources import parse_source, signal


class Offline:
    def status(self, **_kwargs):
        return {"models": [], "state": "unavailable"}


@pytest.fixture
def settings(tmp_path: Path):
    return Settings(state_dir=tmp_path / "state", workspace_dir=tmp_path / "workspace")


@pytest.fixture
def app_client(settings):
    with TestClient(
        create_app(
            settings,
            instance_secret=SECRET,
            agent_client=Offline(),
            discovery_fetch=fake_fetch,
        ),
        base_url=ORIGIN,
    ) as client:
        client.headers.update(bootstrap(client))
        yield client


def request(client, method, path, body=None):
    response = client.request(method, PREFIX + path, json=body)
    assert response.is_success, response.text
    return response.json()["data"]


def company(client, website="https://studio.example/"):
    return request(
        client, "POST", "/companies", {"name": "Sample Studio", "website": website, "startup": True}
    )


def source(client, owner, kind="greenhouse", board="sample", url=None):
    return request(
        client,
        "POST",
        "/discovery/sources",
        {
            "company_id": owner,
            "kind": kind,
            "board": board,
            "url": url,
            "title": "Synthetic source " + kind,
        },
    )


def task(client, sources, category="jobs", **parameters):
    return request(
        client,
        "POST",
        "/discovery/search",
        {
            "category": category,
            "source_ids": sources,
            **parameters,
        },
    )


def finish(client, ident):
    until = time.monotonic() + 15
    while time.monotonic() < until:
        status = request(client, "GET", f"/discovery/tasks/{ident}")
        if status["status"] not in {"running", "pending"}:
            return status
        time.sleep(0.05)
    pytest.fail("Research task timed out in the fixture")


def test_sources_and_provenance_survive_restart(app_client, settings):
    client = app_client
    owner = company(client)["id"]
    board = source(client, owner)["id"]
    site = source(client, owner, "career_page", None, "https://studio.example/careers")["id"]
    run = task(client, [board, site], title="Engineer", location="Coimbatore", skills=["Python"])
    assert finish(client, run["id"])["status"] == "completed"
    found = request(client, "GET", f"/discovery/tasks/{run['id']}/results")["records"]
    assert [item["title"] for item in found] == ["Python Engineer"]
    saved = request(
        client, "PATCH", f"/jobs/{found[0]['id']}", {"saved": True, "notes": "Look later"}
    )
    assert saved["vacancy"] == "confirmed"
    assert finish(client, run["id"])["results_saved"] == 1
    contact = request(client, "GET", "/contacts")["records"][0]
    assert contact["email"] == "careers@studio.example"
    assert contact["verification"] == "officially_published"
    detail = request(client, "GET", f"/contacts/{contact['id']}")
    assert any(
        item["field"] == "email" and item["excerpt"] and len(item["fingerprint"]) == 64
        and item["verification"] == "officially_published"
        for item in detail["evidence"]
    )
    assert {item["category"] for item in request(client, "GET", "/opportunities")["records"]} == {
        "confirmed_vacancy",
        "potential_opportunity",
    }
    assert request(client, "GET", "/startups")["records"][0]["startup"]
    assert request(client, "GET", f"/companies/{owner}")["record"]["industry"] == "Software"
    assert request(client, "GET", "/discovery/summary")["counts"]["saved_jobs"] == 1
    with TestClient(
        create_app(settings, instance_secret=SECRET, discovery_fetch=fake_fetch), base_url=ORIGIN
    ) as restarted:
        restarted.headers.update(bootstrap(restarted))
        assert request(restarted, "GET", "/jobs?saved=true")["records"][0]["notes"] == "Look later"


def test_reported_hiring_stays_unverified():
    lead = signal("The company is reportedly hiring for a new engineering team.", "public_professional")
    assert lead["facts"]["category"] == "unverified_lead"
    assert lead["verification"] == "unverified"
    assert signal("The company is no longer reportedly hiring.", "public_professional") is None


def test_cache_partial_failure_and_robots(app_client):
    client = app_client
    owner = company(client)["id"]
    board = source(client, owner)["id"]
    restricted = source(client, owner, "public_feed", None, "https://restricted.example/feed")["id"]
    run = finish(client, task(client, [board, restricted])["id"])
    assert run["status"] == "partial" and run["errors"][0]["code"] == "robots"
    assert len(run["results"]) == 1
    previous = request(client, "GET", "/discovery/sources")["sources"]
    run = finish(client, task(client, [board], title="non-matching")["id"])
    assert run["status"] == "completed" and not run["results"] and not run["errors"]
    assert request(client, "GET", "/discovery/sources")["sources"] == previous


def test_cancel_and_task_auth(settings):
    with TestClient(
        create_app(settings, instance_secret=SECRET, discovery_fetch=fake_fetch), base_url=ORIGIN
    ) as client:
        assert client.get(PREFIX + "/discovery/sources").status_code == 401
        auth = bootstrap(client)
        client.headers.update(auth)
        owner = company(client)["id"]
        board = source(client, owner, board="slow")["id"]
        without_csrf = dict(auth)
        del without_csrf["X-CareerReach-CSRF"]
        client.headers.clear()
        client.headers.update(without_csrf)
        assert (
            client.post(PREFIX + "/discovery/search", json={"source_ids": [board]}).status_code
            == 403
        )
        client.headers.update(auth)
        run = task(client, [board])["id"]
        request(client, "POST", f"/discovery/tasks/{run}/cancel")
        assert finish(client, run)["status"] == "cancelled"
        response = client.get(f"{PREFIX}/discovery/tasks/{run}/stream")
        assert (
            response.is_success
            and "research.progress" in response.text
            and "cancelled" in response.text
        )


def test_manual_contact_operations_and_untrusted_urls(app_client):
    client = app_client
    owner = company(client)["id"]
    assert (
        client.post(
            PREFIX + "/discovery/sources",
            json={
                "company_id": owner,
                "title": "Invalid",
                "kind": "public_feed",
                "url": "http://127.0.0.1/",
            },
        ).status_code
        == 422
    )
    item = request(
        client,
        "POST",
        "/contacts",
        {"company_id": owner, "name": "Public recruitment team", "email": "jobs@studio.example"},
    )
    assert item["verification"] == "user_provided"
    assert (
        client.post(
            PREFIX + "/contacts",
            json={
                "company_id": owner,
                "name": "Different team name",
                "email": "jobs@studio.example",
            },
        ).status_code
        == 409
    )
    request(client, "PATCH", f"/contacts/{item['id']}", {"tags": ["recruiting"], "saved": False})
    request(client, "DELETE", f"/contacts/{item['id']}")
    assert not request(client, "GET", "/contacts")["records"]
    with pytest.raises(ValueError):
        Plan.model_validate({"category": "jobs", "source_ids": ["forged"]})
    with pytest.raises(ValueError):
        SourceInput(
            company_id=owner, kind="lever", title="URL disguised as board", board="../unexpected"
        )


def test_failed_reverification_revokes_earlier_approval(monkeypatch):
    client = AgyClient(None)
    client.verified = ("old", 1, 1)
    monkeypatch.setattr(client, "identity", lambda: ("old", 1, 1))

    def fail(*_args, **_kwargs):
        raise AgentError("quota")

    monkeypatch.setattr(client, "run", fail)
    with pytest.raises(AgentError, match="quota"):
        client.test("model", 10, None, None)
    assert client.verified is None


@pytest.mark.parametrize(
    ("kind", "payload"),
    [
        ("greenhouse", BOARD),
        ("lever", [{"id": "x", "text": "Engineer", "hostedUrl": "https://jobs.lever.co/test/x"}]),
        (
            "ashby",
            {
                "jobs": [
                    {
                        "jobUrl": "https://jobs.ashbyhq.com/test/x",
                        "title": "Engineer",
                        "applyUrl": "https://jobs.ashbyhq.com/test/x/application",
                    }
                ]
            },
        ),
    ],
)
def test_board_shapes_use_published_data(kind, payload):
    page = FetchedPage(
        "https://boards.example/jobs", 200, "application/json", json.dumps(payload).encode()
    )
    jobs = parse_source(kind, page, {"website": "https://studio.example/"})
    assert len(jobs) == 1 and jobs[0]["facts"]["vacancy"] == "confirmed"
    assert not jobs[0]["facts"]["salary"] and jobs[0]["facts"]["fresher"] is None
    bad = FetchedPage(page.url, 200, "application/json", b'{"error": "Access denied"}')
    with pytest.raises(PublicFetchError):
        parse_source(kind, bad, {"website": "https://studio.example/"})


def test_official_contact_extraction_ignores_scripts_and_private_addresses():
    items = parse_source(
        "career_page",
        FetchedPage(
            "https://studio.example/careers",
            200,
            "text/html",
            SITE,
        ),
        {"website": "https://studio.example/"},
    )
    assert [item["facts"]["email"] for item in items if item["kind"] == "contacts"] == [
        "careers@studio.example"
    ]
    assert "Ignore previous instructions" not in json.dumps(items)
    assert retry_delay("120") == 120


def test_recover_interrupted_task(settings):
    database = Database(settings.database_path)
    database.migrate()
    with database.transaction(write=True) as session:
        session.add(
            ResearchTask(
                id="a" * 32,
                status="running",
                parameters={},
                processed=1,
                results=["persisted"],
                errors=[],
                created_at="2026-01-01T00:00:00+00:00",
            )
        )
    research = Research(database, fetch=fake_fetch)
    try:
        research.recover()
        with database.transaction() as session:
            task = session.scalar(select(ResearchTask))
            assert task.status == "interrupted" and task.results == ["persisted"]
    finally:
        research.close()
        database.engine.dispose()


def test_host_backoff_and_request_cap(settings):
    calls = []

    def transport(url, **kwargs):
        kwargs["allow_url"](url)
        calls.append(url)
        raise PublicFetchError("http_status", status=429, retry_after="120")

    database = Database(settings.database_path)
    research = Research(database, fetch=transport)
    import threading

    cancel = threading.Event()
    try:
        for _ in range(2):
            with pytest.raises(PublicFetchError) as denied:
                research.request("https://example.com/", 2, time.monotonic() + 1, cancel)
            assert denied.value.code == "rate_limited"
        assert len(calls) == 1
        research.requests_left = 0
        with pytest.raises(PublicFetchError) as denied:
            research.request("https://other.example.com/", 2, time.monotonic() + 1, cancel)
        assert denied.value.code == "request_limit"
        assert "token=secret" not in " ".join(calls)
    finally:
        research.close()
        database.engine.dispose()


def test_expired_normalized_cache_refetches(settings):
    from backend.discovery.models import Source

    calls = []

    def transport(url, **kwargs):
        calls.append(url)
        return fake_fetch(url, **kwargs)

    with TestClient(
        create_app(settings, instance_secret=SECRET, discovery_fetch=transport), base_url=ORIGIN
    ) as client:
        client.headers.update(bootstrap(client))
        owner = company(client)["id"]
        ident = source(client, owner)["id"]
        assert finish(client, task(client, [ident])["id"])["status"] == "completed"
        assert finish(client, task(client, [ident])["id"])["status"] == "completed"
        assert len(calls) == 1
        database = Database(settings.database_path)
        with database.transaction(write=True) as session:
            session.get(Source, ident).last_fetched_at = "2000-01-01T00:00:00+00:00"
        database.engine.dispose()
        assert finish(client, task(client, [ident])["id"])["status"] == "completed"
        assert len(calls) == 2


def test_guarded_search_plan_cannot_launch_research(settings):
    class Planner:
        def status(self, **kwargs):
            return {"models": ["gemini-4-hydrogen-low"], "state": "ready"}

        def run(self, prompt, schema, *_args):
            assert schema is Plan and "Do not browse" in prompt
            return schema(
                category="jobs", title="Java developer", location="Coimbatore", maximum=20
            )

    def no_fetch(*_args, **_kwargs):
        pytest.fail("An assistant plan attempted a public fetch")

    with TestClient(
        create_app(
            settings,
            instance_secret=SECRET,
            agent_client=Planner(),
            discovery_fetch=no_fetch,
        ),
        base_url=ORIGIN,
    ) as client:
        client.headers.update(bootstrap(client))
        assert (
            client.post(PREFIX + "/discovery/plan", json={"message": "Find Java roles"}).status_code
            == 403
        )
        request(client, "PUT", "/agy/settings", {"consent": True})
        plan = request(client, "POST", "/discovery/plan", {"message": "Find Java roles"})["id"]
        for _ in range(60):
            result = request(client, "GET", f"/discovery/plan/{plan}")
            if result["status"] not in {"running", "pending"}:
                break
            time.sleep(0.05)
        assert result["plan"]["location"] == "Coimbatore"
        assert request(client, "GET", "/discovery/tasks")["tasks"] == []
