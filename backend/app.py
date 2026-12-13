import json
import logging
import re
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

from backend.agent.api import router_for
from backend.agent.client import AgentError, AgyClient
from backend.agent.service import Assistant, ResumeProvider
from backend.config import Settings, load_settings
from backend.database import Database
from backend.discovery.api import router_for as discovery_router
from backend.discovery.fetch import fetch_public_url
from backend.discovery.service import Research
from backend.local_http import LocalHTTPMiddleware, LocalSession, data, error
from backend.onboarding_api import onboarding_router
from backend.runtime import HOST, app_version, browser_grant, instance_proof
from backend.workspace_api import workspace_router

logger = logging.getLogger("careerreach.app")


def create_app(
    settings: Settings | None = None, *, port: int | None = None, instance_secret: str | None = None,
    agent_client=None, discovery_fetch=fetch_public_url,
) -> FastAPI:
    settings = settings or load_settings()
    port = port or settings.port
    instance_secret = instance_secret or secrets.token_hex(32)
    session = LocalSession(HOST, port, browser_grant(instance_secret))
    database = Database(settings.database_path)
    assistant = Assistant(database, agent_client or AgyClient(settings.agy_path))
    research = Research(database, fetch=discovery_fetch, cache_seconds=settings.research_cache_seconds)
    frontend: Path = settings.frontend_dir.resolve()
    version = app_version()

    @asynccontextmanager
    async def lifespan(_app):
        try:
            database.migrate()
            assistant.recover()
            research.recover()
            logger.info(json.dumps({"event": "startup", "port": port}))
            yield
        except Exception:
            logger.error(json.dumps({"event": "lifecycle_failed"}))
            raise RuntimeError(
                "CareerReach lifecycle failed. Check the data directory and database."
            ) from None
        finally:
            research.close()
            assistant.close()
            database.engine.dispose()
            logger.info(json.dumps({"event": "shutdown"}))

    app = FastAPI(version=version, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(LocalHTTPMiddleware, session=session)

    @app.exception_handler(AgentError)
    async def assistant_error(request: Request, exc: AgentError):
        status = 403 if exc.code in {"consent", "permission"} else 409
        return error(request, status, exc.code, str(exc))

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        messages = {404: "Resource not found.", 405: "Method not allowed."}
        message = messages.get(exc.status_code, "Request failed.")
        response = error(request, exc.status_code, f"http_{exc.status_code}", message)
        if exc.headers and "Allow" in exc.headers:
            response.headers["Allow"] = exc.headers["Allow"]
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        first = exc.errors()[0]
        location = first["loc"]
        field = ".".join(str(part) for part in location[1:])
        if first["type"] != "extra_forbidden" and re.fullmatch(r"[a-z_0-9.]{1,100}", field):
            return error(request, 422, "invalid_request", f"Check the value for {field}.")
        return error(request, 422, "invalid_request", "Request validation failed.")

    api = APIRouter(prefix="/api/v1")

    @api.get("/health")
    def health(request: Request):
        payload = {"status": "ok"}
        challenge = request.headers.get("x-careerreach-challenge", "")
        if re.fullmatch(r"[0-9a-f]{32}", challenge):
            payload["proof"] = instance_proof(instance_secret, challenge)
        return data(request, payload)

    @api.get("/ready")
    def ready(request: Request):
        try:
            if database.schema_revision():
                return data(request, {"status": "ready"})
        except SQLAlchemyError:
            pass
        return error(request, 503, "not_ready", "The local database is unavailable.")

    @api.post("/session")
    def start_session(request: Request):
        return data(request, {"session_token": session.token, "csrf_token": session.csrf})

    @api.get("/system")
    def system(request: Request):
        return data(request, {"version": version, "port": port, "database": "SQLite", "email_sending": False})

    api.include_router(workspace_router(database))
    api.include_router(onboarding_router(database, ResumeProvider(assistant)))
    api.include_router(router_for(assistant))
    api.include_router(discovery_router(research, assistant))
    app.include_router(api)

    if (frontend / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=frontend / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def dashboard(request: Request, path: str):
        if path.split("/", 1)[0] in {"api", "assets"} or "." in path:
            return error(request, 404, "http_404", "Resource not found.")
        index = frontend / "index.html"
        if index.is_file():
            return FileResponse(index)
        return error(request, 503, "dashboard_missing", "Build the dashboard with scripts/setup-dev.ps1.")

    return app
