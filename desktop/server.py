import json
import logging
import secrets
import socket
import threading
import time
from dataclasses import dataclass
from hmac import compare_digest

import httpx
import uvicorn
from filelock import FileLock, Timeout

from backend.app import create_app
from backend.config import Settings
from backend.runtime import HOST, browser_grant, instance_proof


class LaunchError(RuntimeError):
    pass


@dataclass(frozen=True)
class Instance:
    port: int
    secret: str

    @property
    def url(self) -> str:
        return f"http://{HOST}" if self.port == 80 else f"http://{HOST}:{self.port}"

    @property
    def access_url(self) -> str:
        return f"{self.url}/#launch={browser_grant(self.secret)}"


def active_instance(settings: Settings) -> Instance | None:
    try:
        record = json.loads(settings.instance_path.read_text(encoding="utf-8"))
        instance = Instance(record["port"], record["secret"])
        if type(instance.port) is not int or not 1 <= instance.port <= 65535:
            return None
        if not isinstance(instance.secret, str) or len(bytes.fromhex(instance.secret)) != 32:
            return None
        challenge = secrets.token_hex(16)
        with httpx.Client(trust_env=False, timeout=0.5) as client:
            response = client.get(
                f"{instance.url}/api/v1/health", headers={"X-CareerReach-Challenge": challenge}
            )
            response.raise_for_status()
            proof = response.json()["data"]["proof"]
            if compare_digest(proof, instance_proof(instance.secret, challenge)):
                response = client.get(f"{instance.url}/api/v1/ready")
                if response.status_code == 200 and response.json()["data"]["status"] == "ready":
                    return instance
    except (OSError, ValueError, TypeError, KeyError, httpx.HTTPError):
        pass
    return None


def reserve_socket(preferred: int) -> socket.socket:
    for port in (preferred, 0):
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            listener.bind((HOST, port))
            return listener
        except OSError:
            listener.close()
    raise LaunchError("CareerReach could not reserve a loopback port.")


def _wait_for_instance(
    settings: Settings, cancel: threading.Event, *, deadline: float = float("inf"),
) -> Instance | None:
    while not cancel.is_set() and time.monotonic() < deadline:
        instance = active_instance(settings)
        if instance:
            return instance
        cancel.wait(0.15)
    return None


def _serve(settings: Settings, on_ready) -> None:
    if not (settings.frontend_dir / "index.html").is_file():
        raise LaunchError("Build the dashboard first with scripts/setup-dev.ps1.")
    with reserve_socket(settings.port) as listener:
        instance = Instance(listener.getsockname()[1], secrets.token_hex(32))
        cancel = threading.Event()

        def notify_ready() -> None:
            ready = _wait_for_instance(settings, cancel)
            if ready and not cancel.is_set():
                on_ready(ready)

        notifier = threading.Thread(target=notify_ready, daemon=True)
        config = uvicorn.Config(
            create_app(settings, port=instance.port, instance_secret=instance.secret),
            host=HOST, port=instance.port, access_log=False, proxy_headers=False,
            log_level="warning", ws="none",
        )
        server = uvicorn.Server(config)
        temporary = settings.instance_path.with_suffix(".tmp")
        try:
            temporary.write_text(json.dumps(vars(instance)), encoding="utf-8")
            temporary.replace(settings.instance_path)
            notifier.start()
            logging.getLogger("careerreach").setLevel(logging.INFO)
            server.run(sockets=[listener])
            if not server.started:
                raise LaunchError("CareerReach failed to start. Check the local workspace and database.")
        finally:
            cancel.set()
            if notifier.ident is not None:
                notifier.join()
            temporary.unlink(missing_ok=True)
            settings.instance_path.unlink(missing_ok=True)


def start_or_connect(settings: Settings, on_ready) -> None:
    settings.state_dir.mkdir(parents=True, exist_ok=True)
    lock = FileLock(settings.state_dir / "server.lock")
    try:
        lock.acquire(timeout=0)
    except Timeout:
        instance = _wait_for_instance(settings, threading.Event(), deadline=time.monotonic() + 12)
        if instance is None:
            raise LaunchError("A CareerReach launcher holds the lock, but its server did not become ready.")
        on_ready(instance)
    else:
        try:
            _serve(settings, on_ready)
        finally:
            lock.release()
