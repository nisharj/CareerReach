import json
import sys
import threading
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_workspace import ORIGIN, PREFIX, SECRET, bootstrap, make_docx, upload

from backend.agent.client import AgentError, AgyClient, failure, prepare_guard, stream_run, usage_buckets
from backend.agent.context import prompt_for
from backend.agent.models import Guidance, Task
from backend.app import create_app
from backend.database import Database


class FakeAgent:
    last_error = None

    def __init__(self):
        self.calls = []

    def status(self, *, usage=False):
        return {
            "state": "ready",
            "path": "test provider",
            "version": None,
            "authenticated": True,
            "models": ["gemini-4-hydrogen-low", "fake-alternate"],
            "usage": [],
            "error": None,
        }

    def test(self, model, timeout, cancel, delta):
        return None

    def run(self, prompt, schema, model, timeout, cancel, delta):
        self.calls.append((prompt, model))
        if schema.__name__ == "ResumeExtraction":
            if "quota-fixture" in prompt:
                raise AgentError("quota")
            if "invalid-fixture" in prompt:
                return schema(
                    facts=[{"field": "name", "value": "Invented", "evidence": "Not in the resume"}]
                )
            return schema(
                facts=[
                    {
                        "field": "name",
                        "value": "Sample Candidate",
                        "evidence": "Name: Sample Candidate",
                    }
                ]
            )
        if "quota-fixture" in prompt:
            raise AgentError("quota")
        if "pause-fixture" in prompt:
            delta("Working on your request")
            if cancel.wait(12):
                raise AgentError("cancelled")
            raise AgentError("timeout")
        delta("Here is a")
        time.sleep(0.35)
        delta(" plan")
        return schema(answer="**Here is a plan.**")


@pytest.fixture
def settings(tmp_path):
    from backend.config import Settings

    return Settings(state_dir=tmp_path / "state", workspace_dir=tmp_path / "workspace")


@pytest.fixture
def agent(settings):
    fake = FakeAgent()
    with TestClient(
        create_app(settings, instance_secret=SECRET, agent_client=fake), base_url=ORIGIN
    ) as client:
        client.headers.update(bootstrap(client))
        yield client, fake


def create_chat(client):
    return client.post(PREFIX + "/conversations", json={}).json()["data"]["id"]


def permit(client, **kwargs):
    response = client.put(PREFIX + "/agy/settings", json={"consent": True, **kwargs})
    assert response.status_code == 200


def send(client, ident, message, **kwargs):
    return client.post(
        PREFIX + "/conversations/" + ident + "/messages", json={"message": message, **kwargs}
    )


def wait_status(client, ident, expected):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        result = client.get(PREFIX + "/agent/tasks/" + ident).json()["data"]
        if result["status"] == expected:
            return result
        time.sleep(0.05)
    pytest.fail(f"Expected {expected}, got {result['status']}")


def test_guarded_stream_and_failure_classification(tmp_path):
    marker = prepare_guard(tmp_path)
    assert not marker.exists()
    assert "deny" in (tmp_path / ".agents/deny_tools.py").read_text(encoding="utf-8")
    assert failure("quota 429") == "quota"
    assert failure("TLS handshake timeout") == "network"
    assert failure("", "print_timeout") == "timeout"
    stream = [
        {
            "event": "step_update",
            "step_update": {"step_type": "agent_response", "text_delta": "hello"},
        },
        {"event": "result", "result": {"status": "SUCCESS", "structured_output": {"status": "ok"}}},
    ]
    source = "import sys; sys.stdout.write(" + repr("\n".join(map(json.dumps, stream))) + ")"
    deltas = []
    assert stream_run(
        [sys.executable, "-c", source], tmp_path, 5, threading.Event(), deltas.append
    ) == {"status": "ok"}
    assert deltas == ["hello"]
    invalid = {
        "event": "step_update",
        "step_update": {"step_type": "tool", "tool_name": "unapproved"},
    }
    with pytest.raises(AgentError, match="tool restrictions"):
        stream_run(
            [sys.executable, "-c", f"print({json.dumps(invalid)!r})"],
            tmp_path,
            5,
            threading.Event(),
            print,
        )
    with pytest.raises(AgentError, match="timed out"):
        stream_run(
            [sys.executable, "-c", "import time; time.sleep(5)"],
            tmp_path,
            0.15,
            threading.Event(),
            print,
        )


def test_failed_guard_prevents_candidate_context_from_being_sent(tmp_path, monkeypatch):
    from backend.agent import client as agent_client

    client = AgyClient(None)
    identity = (tmp_path / "agy.exe", 1, 1)
    monkeypatch.setattr(client, "identity", lambda: identity)
    monkeypatch.setattr(agent_client.poc, "probe_version", lambda _: "1.5.30")
    prompts = []
    invocations = []
    monkeypatch.setattr(
        agent_client.poc,
        "build_print_command",
        lambda _path, prompt, **_kwargs: prompts.append(prompt) or ["synthetic probe"],
    )
    monkeypatch.setattr(agent_client, "prepare_guard", lambda directory: directory / "finish")

    def fail_with_quota(args, *_args):
        invocations.append(args)
        raise AgentError("quota")

    monkeypatch.setattr(agent_client, "stream_run", fail_with_quota)
    with pytest.raises(AgentError, match="quota"):
        client.test("gemini-4-hydrogen-low", 45, threading.Event(), lambda _: None)

    candidate_prompt = prompt_for(
        "resume",
        "Review my application.",
        {
            "get_candidate_profile": {"email": "candidate@example.invalid"},
            "get_selected_resume_text": "Private resume text for the test candidate.",
        },
    )
    with pytest.raises(AgentError, match="Run the guarded inference test"):
        client.run(
            candidate_prompt,
            Guidance,
            "gemini-4-hydrogen-low",
            45,
            threading.Event(),
            lambda _: None,
        )

    assert prompts == ["Return structured status ok. No tools are needed."]
    assert invocations == [["synthetic probe"]]
    assert "candidate@example.invalid" not in prompts[0]
    assert "Private resume text" not in prompts[0]
    assert client.verified is None


def test_discovery_and_allowlisted_diagnostics(tmp_path, monkeypatch):
    from backend.agent.client import discover

    binary = tmp_path / "agy.exe"
    binary.write_bytes(b"fake")
    monkeypatch.setenv("AGY_EXECUTABLE", str(binary))
    assert discover(None) == binary
    assert discover("relative.exe") is None
    usage = {
        "command": {
            "data": {
                "groups": [
                    {
                        "buckets": [
                            {"remaining_fraction": 0.0, "reset_time": "private@invalid.test"},
                        ]
                    }
                ]
            }
        }
    }
    assert usage_buckets(usage) == [{"remaining_fraction": 0.0, "reset_time": None}]


def test_consent_context_stream_search_and_history(agent):
    client, fake = agent
    conversation = create_chat(client)
    assert send(client, conversation, "No consent").status_code == 403
    permit(client, model="fake-alternate")
    profile = {
        "name": "Test Candidate",
        "email": "private@example.test",
        "skills": [{"name": "SQL"}],
    }
    client.put(PREFIX + "/profile", json={"profile": profile, "revision": None}).raise_for_status()
    response = send(client, conversation, "What fits?", context={"profile": True})
    response.raise_for_status()
    task = response.json()["data"]["id"]
    stream = client.get(PREFIX + "/agent/tasks/" + task + "/stream")
    assert "task.completed" in stream.text
    assert "**Here is a plan.**" in stream.text
    assert "What fits?" in fake.calls[0][0]
    assert "SQL" in fake.calls[0][0] and "private@example.test" not in fake.calls[0][0]
    assert fake.calls[0][1] == "fake-alternate"
    assert (
        client.get(PREFIX + "/conversations?q=fits").json()["data"]["conversations"][0]["id"]
        == conversation
    )
    history = client.get(PREFIX + "/agent/history?status=completed").json()["data"]["tasks"][0]
    assert "message" not in history and "answer" not in history
    assert any(action["tool"] == "get_candidate_skills" for action in history["actions"])
    next_task = send(client, conversation, "Continue", context={"history": True}).json()["data"][
        "id"
    ]
    wait_status(client, next_task, "completed")
    assert "What fits?" in fake.calls[1][0]


def test_cancel_concurrency_retry_and_quota(agent):
    client, _ = agent
    permit(client)
    conversation = create_chat(client)
    running = send(client, conversation, "pause-fixture").json()["data"]["id"]
    wait_status(client, running, "running")
    assert send(client, conversation, "Another turn").json()["error"]["code"] == "busy"
    client.post(PREFIX + "/agent/tasks/" + running + "/cancel").raise_for_status()
    wait_status(client, running, "cancelled")
    task = send(client, conversation, "quota-fixture").json()["data"]["id"]
    assert wait_status(client, task, "failed")["error_code"] == "quota"
    retry = client.post(PREFIX + "/agent/tasks/" + task + "/retry").json()["data"]
    assert retry["retry_of"] == task


@pytest.mark.parametrize(
    ("extra", "expected"),
    [
        ("", "structured"),
        ("quota-fixture", "fallback_quota"),
        ("invalid-fixture", "fallback_invalid"),
    ],
)
def test_online_onboarding_is_explicit_and_falls_back(agent, extra, expected):
    client, fake = agent
    doc = upload(client, "synthetic.docx", make_docx("Name: Sample Candidate", extra)).json()[
        "data"
    ]
    draft = client.post(PREFIX + "/onboarding/start", json={"resume_id": doc["id"]}).json()["data"]
    result = client.post(
        PREFIX + "/onboarding/analyze", json={"revision": draft["revision"], "online_consent": True}
    )
    result.raise_for_status()
    state = result.json()["data"]
    assert state["extraction_status"] == expected and state["draft"]["name"] == "Sample Candidate"
    assert client.get(PREFIX + "/profile").json()["data"]["profile"] is None
    assert len(fake.calls) == 1


def test_restart_marks_tasks_without_replaying_and_requires_stream_auth(settings):
    fake = FakeAgent()
    with TestClient(
        create_app(settings, instance_secret=SECRET, agent_client=fake), base_url=ORIGIN
    ) as client:
        client.headers.update(bootstrap(client))
        permit(client)
        ident = create_chat(client)
        task = send(client, ident, "persisted question").json()["data"]["id"]
        wait_status(client, task, "completed")
    database = Database(settings.database_path)
    with database.transaction(write=True) as session:
        row = session.scalar(select(Task).where(Task.id == task))
        row.state = "running"
    database.engine.dispose()
    with TestClient(
        create_app(settings, instance_secret=SECRET, agent_client=fake), base_url=ORIGIN
    ) as client:
        assert client.get(PREFIX + "/agent/tasks/" + task + "/stream").status_code == 401
        client.headers.update(bootstrap(client))
        wait_status(client, task, "interrupted")
        assert (
            client.get(PREFIX + "/conversations/" + ident).json()["data"]["turns"][0]["message"]
            == "persisted question"
        )
        assert len(fake.calls) == 1
