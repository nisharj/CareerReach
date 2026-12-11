import json
import logging
import secrets
from hmac import compare_digest
from uuid import uuid4

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger("careerreach.http")
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def error(request: Request, status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        {"data": None, "error": {"code": code, "message": message}, "request_id": request.state.request_id},
        status_code=status,
    )


def data(request: Request, payload: dict, status: int = 200) -> JSONResponse:
    return JSONResponse({"data": payload, "error": None, "request_id": request.state.request_id}, status)


def matches(value: str | None, expected: str) -> bool:
    return value is not None and compare_digest(value.encode("utf-8"), expected.encode("ascii"))


class LocalSession:
    def __init__(self, host: str, port: int, grant: str) -> None:
        self.authority = host if port == 80 else f"{host}:{port}"
        self.origin = f"http://{self.authority}"
        self.grant = grant
        self.token = secrets.token_urlsafe(32)
        self.csrf = secrets.token_urlsafe(32)

    def authorize(self, request: Request) -> JSONResponse | None:
        if request.headers.getlist("host") != [self.authority]:
            return error(request, 400, "invalid_host", "Use the dashboard URL shown by CareerReach.")
        origins = request.headers.getlist("origin")
        unsafe = request.method not in SAFE_METHODS
        if (origins or unsafe) and origins != [self.origin]:
            return error(request, 403, "invalid_origin", "This request must come from the local dashboard.")

        path = request.scope["path"].rstrip("/")
        if path == "/api/v1/session" and request.method == "POST":
            if (
                request.headers.getlist("x-careerreach-client") != ["dashboard"]
                or request.headers.get("sec-fetch-site", "same-origin") != "same-origin"
            ):
                return error(request, 403, "invalid_client", "Open the local dashboard to start a session.")
            if not matches(request.headers.get("x-careerreach-launch"), self.grant):
                return error(request, 403, "launch_required", "Open CareerReach from the launcher.")
        elif (path == "/api" or path.startswith("/api/")) and (
            unsafe or path not in {"/api/v1/health", "/api/v1/ready"}
        ):
            if not matches(request.headers.get("x-careerreach-session"), self.token):
                return error(request, 401, "unauthorized", "A local dashboard session is required.")
            if unsafe and not matches(request.headers.get("x-careerreach-csrf"), self.csrf):
                return error(request, 403, "invalid_csrf", "Refresh the dashboard session before retrying.")
        return None


class LocalHTTPMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, session: LocalSession) -> None:
        super().__init__(app)
        self.session = session

    async def dispatch(self, request: Request, call_next):
        request.state.request_id = uuid4().hex
        response = self.session.authorize(request)
        if response is None:
            try:
                response = await call_next(request)
            except Exception:
                logger.error(json.dumps({"event": "request_failed", "request_id": request.state.request_id}))
                response = error(request, 500, "internal_error", "An internal error occurred.")
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            "connect-src 'self'; font-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        )
        if not request.scope["path"].startswith("/assets/"):
            response.headers["Cache-Control"] = "no-store"
        return response
