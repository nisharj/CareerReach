"""Isolated Edge fixture, with an injected provider and synthetic data only."""

import os
import secrets
import socket

import uvicorn
from discovery_fixtures import fake_fetch
from test_agent import FakeAgent

from backend.agent.client import AgyClient
from backend.app import create_app
from backend.config import Settings
from backend.runtime import browser_grant

settings = Settings()
secret = secrets.token_hex(32)
fixture = os.environ.get("CAREERREACH_E2E_RESEARCH") == "1"
options = {"agent_client": AgyClient("missing-test-agy.exe"), "discovery_fetch": fake_fetch} if fixture else {
    "agent_client": FakeAgent(),
}
listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
listener.bind(("127.0.0.1", 0))
port = listener.getsockname()[1]
print(f"ACCESS http://127.0.0.1:{port}/#launch={browser_grant(secret)}", flush=True)
uvicorn.Server(uvicorn.Config(
    create_app(settings, port=port, instance_secret=secret, **options),
    host="127.0.0.1", port=port, access_log=False, log_level="warning", proxy_headers=False, ws="none",
)).run(sockets=[listener])
