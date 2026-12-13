import json
import os
import socket
import subprocess
import sys
import time

import httpx
import pytest
from alembic import command
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from typer.testing import CliRunner

from backend.app import create_app
from backend.config import SOURCE_ROOT, Settings
from backend.database import Database, SystemSetting
from backend.runtime import browser_grant
from desktop import cli
from desktop.server import Instance, active_instance

ORIGIN = "http://127.0.0.1:8765"


@pytest.fixture
def settings(tmp_path):
    frontend = tmp_path / "dist"
    frontend.mkdir()
    (frontend / "index.html").write_text("<h1>CareerReach dashboard</h1>", encoding="utf-8")
    return Settings(state_dir=tmp_path / "state", workspace_dir=tmp_path / "workspace", frontend_dir=frontend)


def test_settings_environment_and_validation(tmp_path, monkeypatch):
    monkeypatch.setenv("CAREERREACH_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("CAREERREACH_PORT", "9123")
    assert Settings().state_dir == tmp_path
    assert Settings().port == 9123
    with pytest.raises(ValidationError):
        Settings(port=65536)
    with pytest.raises(ValidationError, match="outside the source tree"):
        Settings(workspace_dir=SOURCE_ROOT / "private")


def test_health_readiness_spa_and_safe_errors(settings):
    with TestClient(create_app(settings), base_url=ORIGIN) as client:
        health = client.get("/api/v1/health")
        assert health.json() == {
            "data": {"status": "ok"}, "error": None, "request_id": health.headers["X-Request-ID"],
        }
        assert client.get("/api/v1/ready").json()["data"]["status"] == "ready"
        response = client.get("/settings")
        assert "CareerReach dashboard" in response.text
        assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
        assert client.get("/assets/missing.js").status_code == 404
        assert client.get("/no-such-file.js").status_code == 404
        database = Database(settings.database_path)
        with database.engine.begin() as connection:
            connection.execute(text("DROP TABLE settings"))
        database.engine.dispose()
        assert client.get("/api/v1/ready").status_code == 503
        assert client.get("/api/v1/health").status_code == 200


def test_local_session_origin_host_and_csrf(settings):
    secret = "12" * 32
    app = create_app(settings, instance_secret=secret)

    @app.post("/api/v1/test-write")
    def test_write():
        return {"accepted": True}

    with TestClient(app, base_url=ORIGIN) as client:
        assert client.get("/api/v1/health", headers={"Host": "["}).json()["error"]["code"] == "invalid_host"
        assert client.get("/api/v1/health", headers={"Origin": "http://127.0.0.1:9000"}).status_code == 403
        assert client.get("/api/v1/system").status_code == 401
        assert client.post("/api/v1/session").status_code == 403
        assert client.post("/api/v1/session", headers={"Origin": ORIGIN}).status_code == 403
        for origin in ("null", "https://example.com", "http://127.0.0.1:9000"):
            headers = {"Origin": origin, "X-CareerReach-Client": "dashboard"}
            denied = client.post("/api/v1/session", headers=headers)
            assert denied.status_code == 403
            assert "Access-Control-Allow-Origin" not in denied.headers

        headers = {"Origin": ORIGIN, "X-CareerReach-Client": "dashboard"}
        assert client.post("/api/v1/session", headers=headers).json()["error"]["code"] == "launch_required"
        headers["X-CareerReach-Launch"] = browser_grant(secret)
        denied = client.post("/api/v1/session", headers={**headers, "Sec-Fetch-Site": "same-site"})
        assert denied.status_code == 403
        session = client.post("/api/v1/session", headers=headers)
        assert session.headers["Cache-Control"] == "no-store"
        credentials = session.json()["data"]
        auth = {"X-CareerReach-Session": credentials["session_token"]}
        info = client.get("/api/v1/system", headers=auth)
        assert info.status_code == 200
        assert info.json()["data"]["email_sending"] is False
        assert str(settings.workspace_dir) not in info.text
        assert client.post("/api/v1/test-write", headers=auth).status_code == 403
        assert client.post("/api/v1/test-write", headers={**auth, "Origin": ORIGIN}).status_code == 403
        assert client.post("/api/v1/test-write", headers={
            **auth, "Origin": ORIGIN, "X-CareerReach-CSRF": credentials["csrf_token"],
        }).status_code == 200
        assert client.get("/api/v1/unknown", headers=auth).json()["error"]["code"] == "http_404"

    with TestClient(create_app(settings), base_url=ORIGIN) as restarted:
        assert restarted.get("/api/v1/system", headers=auth).status_code == 401


def test_schema_migration_transactions_and_persistence(settings):
    database = Database(settings.database_path)
    database.migrate()
    database.migrate()
    assert database.schema_revision() == "0005"

    with database.engine.begin() as connection:
        assert connection.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
        assert connection.execute(text("PRAGMA journal_mode")).scalar_one() == "wal"
        assert connection.execute(text("PRAGMA busy_timeout")).scalar_one() == 5000
        tables = connection.execute(text("SELECT name FROM sqlite_master WHERE type = 'table'")).scalars()
        assert set(tables) == {
            "settings", "alembic_version", "candidate_profile", "resume_documents", "candidate_onboarding",
            "conversations", "agent_tasks",
            "discovery_records", "discovery_keys", "research_sources", "research_evidence", "discovery_tasks",
        }

    with database.transaction() as session:
        session.add(SystemSetting(key="example", value_json='"persisted"'))
    with pytest.raises(IntegrityError), database.transaction() as session:
        session.add_all([
            SystemSetting(key="rolled_back", value_json="null"),
            SystemSetting(key="example", value_json="null"),
        ])
    database.engine.dispose()

    reopened = Database(settings.database_path)
    with reopened.transaction() as session:
        assert session.get(SystemSetting, "example").value_json == '"persisted"'
        assert session.get(SystemSetting, "rolled_back") is None

    config = reopened.migration_config()
    with reopened.engine.begin() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        config.attributes["connection"] = connection
        command.downgrade(config, "base")
    reopened.migrate()
    assert reopened.schema_revision() == "0005"
    reopened.engine.dispose()


def test_cli_commands_and_browser_failure(settings, monkeypatch):
    runner = CliRunner()
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    monkeypatch.setattr(cli, "discover_agy", lambda _path: None)
    instance = Instance(8765, "13" * 32)
    monkeypatch.setattr(cli, "start_or_connect", lambda _settings, ready: ready(instance))
    opened = []
    def open_browser(url):
        opened.append(url)
        return len(opened) == 1

    monkeypatch.setattr(cli.webbrowser, "open", open_browser)
    assert runner.invoke(cli.app, []).exit_code == 0
    assert opened == [instance.access_url]
    assert runner.invoke(cli.app, ["web", "--no-browser"]).exit_code == 0
    assert opened == [instance.access_url]
    fallback = runner.invoke(cli.app, ["web"])
    assert fallback.exit_code == 0
    assert "careerreach url --access" in fallback.output
    assert runner.invoke(cli.app, ["version"]).output.strip() == cli.app_version()
    assert "AGY: unavailable" in runner.invoke(cli.app, ["doctor"]).output
    assert runner.invoke(cli.app, ["status"]).output.strip() == "Stopped"
    assert runner.invoke(cli.app, ["url"]).exit_code == 1

    monkeypatch.setattr(cli, "active_instance", lambda _settings: Instance(8765, "unused"))
    assert runner.invoke(cli.app, ["status"]).output.strip() == f"Running at {ORIGIN}"
    assert runner.invoke(cli.app, ["url"]).output.strip() == ORIGIN
    assert runner.invoke(cli.app, ["url", "--access"]).output.strip().startswith(f"{ORIGIN}/#launch=")
    monkeypatch.setenv("CAREERREACH_PORT", "bogus")
    monkeypatch.setattr(cli, "load_settings", Settings)
    assert runner.invoke(cli.app, ["status"]).exit_code == 2


def cli_env(settings):
    return {
        **os.environ,
        "CAREERREACH_STATE_DIR": str(settings.state_dir),
        "CAREERREACH_WORKSPACE_DIR": str(settings.workspace_dir),
        "CAREERREACH_FRONTEND_DIR": str(settings.frontend_dir),
        "CAREERREACH_PORT": str(settings.port),
    }


def test_status_rejects_a_service_without_ownership_proof(settings, monkeypatch):
    settings.state_dir.mkdir()
    settings.instance_path.write_text(
        json.dumps({"port": 8765, "secret": "a1" * 32}), encoding="utf-8",
    )

    def respond(request):
        assert request.url.path == "/api/v1/health"
        assert len(request.headers["X-CareerReach-Challenge"]) == 32
        return httpx.Response(200, json={"data": {"status": "ok", "proof": "a0" * 32}})

    transport = httpx.MockTransport(respond)
    client = httpx.Client(transport=transport)
    monkeypatch.setattr("desktop.server.httpx.Client", lambda **_kwargs: client)
    assert active_instance(settings) is None


def cli_process(settings, *commands):
    return subprocess.run(
        [sys.executable, "-m", "desktop.cli", *commands],
        env=cli_env(settings), capture_output=True, text=True, timeout=22,
    )


def wait_for_server(settings, process):
    deadline = time.monotonic() + 18
    while time.monotonic() < deadline:
        assert process.poll() is None, process.communicate()
        instance = active_instance(settings)
        if instance:
            return instance
        time.sleep(0.1)
    pytest.fail("Server never became ready.")


def test_launcher_occupied_port_duplicate_stale_record_and_restart(settings):
    with socket.socket() as occupied:
        occupied.bind(("127.0.0.1", 0))
        occupied.listen()
        settings.port = occupied.getsockname()[1]
        settings.state_dir.mkdir()
        settings.instance_path.write_text(json.dumps({"port": 0, "secret": "stale"}), encoding="utf-8")

        for attempt in range(2):
            with subprocess.Popen(
                [sys.executable, "-m", "desktop.cli", "web", "--no-browser"],
                env=cli_env(settings), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            ) as process:
                try:
                    instance = wait_for_server(settings, process)
                    assert instance.port != settings.port
                    url = cli_process(settings, "url")
                    assert url.returncode == 0 and url.stdout.strip() == instance.url
                    duplicate = cli_process(settings, "web", "--no-browser")
                    assert duplicate.returncode == 0 and duplicate.stdout.strip() == instance.url
                    assert process.poll() is None
                    with httpx.Client(trust_env=False) as client:
                        assert "CareerReach dashboard" in client.get(instance.url).text
                    database = Database(settings.database_path)
                    with database.transaction() as session:
                        if attempt == 0:
                            session.add(SystemSetting(key="restart", value_json="true"))
                        else:
                            assert session.get(SystemSetting, "restart").value_json == "true"
                    database.engine.dispose()
                finally:
                    process.kill()
                    process.communicate(timeout=5)
            assert settings.instance_path.is_file()
            assert active_instance(settings) is None


@pytest.mark.parametrize("failure", ["missing_build", "database_directory"])
def test_launcher_reports_startup_failure_and_releases_lock(settings, failure):
    if failure == "missing_build":
        (settings.frontend_dir / "index.html").unlink()
    else:
        settings.database_path.mkdir(parents=True)
    result = cli_process(settings, "web", "--no-browser")
    assert result.returncode == 1
    assert str(settings.workspace_dir) not in result.stderr
    assert not settings.instance_path.exists()
    assert active_instance(settings) is None
    followup = cli_process(settings, "web", "--no-browser")
    assert followup.returncode == 1
    assert "holds the lock" not in followup.stderr
