import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from pydantic import BaseModel

from scripts import phase0_agy_poc as poc

MODEL = poc.DEFAULT_MODEL
SUPPORTED = {"1.5.29", "1.5.30"}
MODEL_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,99}")
MESSAGES = {
    "unavailable": "AGY is unavailable. Configure CAREERREACH_AGY_PATH or install AGY.",
    "authentication": "Sign in to AGY using its CLI, then refresh.",
    "incompatible": "This AGY version is outside the supported guard contract.",
    "quota": "AGY reported a quota limit. Check usage before trying again.",
    "network": "AGY could not reach its inference service.",
    "timeout": "The AGY request timed out.",
    "invalid_output": "AGY returned an invalid or incomplete response.",
    "permission": "The required AGY tool restrictions could not be established.",
    "cancelled": "The task was cancelled.",
    "crash": "The AGY process did not complete successfully.",
    "unsupported_model": "Select a model reported by your installed AGY CLI.",
    "verification": "Run the guarded inference test in Settings before sending data to AGY.",
    "interrupted": "The application stopped before this task finished.",
    "consent": "Approve online processing in Settings before sending a request.",
    "busy": "An AI task is already running. Wait for it or stop it.",
    "context_size": "The request is too large for AGY. Shorten it or select less context.",
}


class AgentError(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(MESSAGES.get(code, "The assistant request could not be completed."))


def discover(configured: str | None) -> Path | None:
    override = configured or os.environ.get("AGY_EXECUTABLE") or os.environ.get("AGY_PATH")
    root = os.environ.get("LOCALAPPDATA")
    candidate = (
        override or shutil.which("agy") or (str(Path(root) / "agy/bin/agy.exe") if root else "")
    )
    if not candidate:
        return None
    path = Path(candidate).expanduser()
    if (
        not path.is_absolute()
        or not path.is_file()
        or (os.name == "nt" and path.suffix.lower() != ".exe")
    ):
        return None
    return path.resolve()


def failure(text: str, reason: str = "") -> str:
    checks = {
        "quota": r"resource.exhausted|quota|rate.limit|\b429\b",
        "authentication": r"unauthenticated|authentication required|not signed in|\b401\b",
        "unsupported_model": r"unsupported model|model not found|unknown model|invalid model",
        "network": r"connection reset|network|tls handshake|dns lookup",
    }
    for code, pattern in checks.items():
        if re.search(pattern, text, re.IGNORECASE):
            return code
    return "timeout" if reason == "print_timeout" else "crash"


def usage_buckets(raw: dict) -> list[dict]:
    command = raw.get("command")
    data = command.get("data") if isinstance(command, dict) else None
    groups = data.get("groups") if isinstance(data, dict) else None
    buckets = []
    for group in groups[:40] if isinstance(groups, list) else []:
        entries = group.get("buckets") if isinstance(group, dict) else None
        for item in entries[:40] if isinstance(entries, list) else []:
            if not isinstance(item, dict):
                continue
            remaining = item.get("remaining_fraction")
            reset = item.get("reset_time")
            if type(remaining) in {int, float} and 0 <= remaining <= 1:
                buckets.append(
                    {
                        "remaining_fraction": remaining,
                        "reset_time": reset
                        if isinstance(reset, str) and re.fullmatch(r"[0-9T:+.Z-]{1,40}", reset)
                        else None,
                    }
                )
    return buckets


class Smoke(BaseModel, extra="forbid"):
    status: str


def prepare_guard(directory: Path) -> Path:
    poc.prepare_isolated_sandbox(directory)
    script = directory / ".agents/deny_tools.py"
    if any(char in str(path) for path in (script, Path(sys.executable)) for char in '%!&^|"\n\r'):
        raise AgentError("permission")
    source = script.read_text(encoding="utf-8")
    script.write_text(
        "from pathlib import Path\n"
        + source.replace(
            "    print(json.dumps({'decision': 'allow'}))",
            "    Path(__file__).with_name('finish-observed').touch()\n"
            "    print(json.dumps({'decision': 'allow'}))",
        ),
        encoding="utf-8",
    )
    marker = script.with_name("finish-observed")
    for name, decision in (("unapproved", "deny"), ("finish", "allow")):
        check = subprocess.run(
            [sys.executable, "-I", str(script)],
            input=json.dumps({"toolCall": {"name": name}}),
            encoding="utf-8",
            capture_output=True,
            timeout=5,
            cwd=directory,
        )
        if check.returncode != 0 or json.loads(check.stdout).get("decision") != decision:
            raise AgentError("permission")
    if not marker.is_file():
        raise AgentError("permission")
    marker.unlink()
    return marker


class AgyClient:
    def __init__(self, configured: str | None):
        self.configured = configured
        self.verified: tuple | None = None
        self.last_error: str | None = None

    def identity(self):
        path = discover(self.configured)
        if not path:
            raise AgentError("unavailable")
        info = path.stat()
        return path, info.st_size, info.st_mtime_ns

    def status(self, *, usage=False):
        result = {
            "state": "unavailable",
            "path": None,
            "version": None,
            "authenticated": None,
            "models": [],
            "usage": [],
            "error": self.last_error,
        }
        try:
            identity = self.identity()
            path = str(identity[0])
            result.update(path=path, state="unknown")
            version = poc.probe_version(path)
            result["version"] = version if re.fullmatch(r"\d+\.\d+\.\d+", version) else None
            if version not in SUPPORTED:
                result["state"] = "incompatible"
                return result
            auth = poc.probe_auth_status(path)
            result["authenticated"] = auth.signed_in if auth.exit_code in {0, 1} else None
            if not auth.signed_in:
                result["state"] = "authentication" if auth.exit_code == 1 else "unknown"
                return result
            result["state"] = "ready" if self.verified == identity else "authenticated"
            if self.last_error == "quota":
                result["state"] = "quota"
            result["models"] = [
                m.model_id for m in poc.probe_models(path) if MODEL_ID.fullmatch(m.model_id)
            ]
            if usage:
                result["usage"] = usage_buckets(poc.probe_usage(path))
        except (AgentError, OSError, subprocess.SubprocessError, poc.AgyContractError, ValueError):
            pass
        return result

    def test(self, model, timeout, cancel, delta):
        self.verified = None
        identity = self.identity()
        result = self.run(
            "Return structured status ok. No tools are needed.",
            Smoke,
            model,
            timeout,
            cancel,
            delta,
            synthetic=True,
        )
        if result.status != "ok" or self.identity() != identity:
            raise AgentError("invalid_output")
        self.verified = identity
        return result

    def run(self, prompt, schema, model, timeout, cancel, delta, *, synthetic=False):
        try:
            identity = self.identity()
            path = str(identity[0])
            if poc.probe_version(path) not in SUPPORTED:
                raise AgentError("incompatible")
            if not synthetic and self.verified != identity:
                raise AgentError("verification")
            if cancel.is_set():
                raise AgentError("cancelled")
            with tempfile.TemporaryDirectory(prefix="careerreach-agy-") as temp:
                directory = Path(temp)
                try:
                    marker = prepare_guard(directory)
                except (ValueError, OSError, subprocess.SubprocessError):
                    raise AgentError("permission") from None
                args = poc.build_print_command(
                    path,
                    prompt,
                    model=model,
                    json_schema=schema.model_json_schema(),
                    print_timeout_seconds=timeout,
                )
                if os.name == "nt" and len(subprocess.list2cmdline(args).encode("utf-16-le")) // 2 > 30000:
                    raise AgentError("context_size")
                result = stream_run(args, directory, timeout, cancel, delta)
                if not marker.is_file():
                    self.verified = None
                    raise AgentError("permission")
                validated = schema.model_validate(result)
                self.last_error = None
                return validated
        except AgentError as exc:
            self.last_error = exc.code
            if exc.code == "permission":
                self.verified = None
            raise
        except (poc.AgyContractError, ValueError, TypeError):
            self.last_error = "invalid_output"
            raise AgentError("invalid_output") from None
        except (OSError, subprocess.SubprocessError):
            self.last_error = "crash"
            raise AgentError("crash") from None


def stream_run(args, directory, timeout, cancel, delta):
    flags = (
        subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    )
    with subprocess.Popen(
        args,
        cwd=directory,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=flags,
    ) as process:
        deadline = time.monotonic() + timeout
        stopped = threading.Event()
        outcome = []
        diagnostics = bytearray()

        def read_stderr():
            while chunk := process.stderr.read1(8192):
                diagnostics.extend(chunk)
                if len(diagnostics) > 32768:
                    del diagnostics[:-32768]

        def watchdog():
            while not stopped.wait(0.05):
                if process.poll() is not None:
                    return
                if cancel.is_set() or time.monotonic() >= deadline:
                    outcome.append("cancelled" if cancel.is_set() else "timeout")
                    terminate(process)
                    return

        stderr = threading.Thread(target=read_stderr, daemon=True)
        watch = threading.Thread(target=watchdog, daemon=True)
        stderr.start()
        watch.start()
        payload = None
        consumed = 0
        try:
            while raw := process.stdout.readline(512_001):
                consumed += len(raw)
                if len(raw) > 512_000 or consumed > 4_000_000:
                    raise AgentError("invalid_output")
                if not raw.strip():
                    continue
                event = poc.parse_stream_json_line(raw.decode("utf-8"))
                if event.step_type == "tool" and event.tool_name != "finish":
                    raise AgentError("permission")
                if event.step_type == "agent_response" and isinstance(event.text_delta, str):
                    delta(event.text_delta)
                if event.event_type == "result":
                    payload = event.raw.get("result")
            code = process.wait(timeout=5)
        finally:
            stopped.set()
            terminate(process)
            watch.join(timeout=15)
            stderr.join(timeout=2)
        if outcome or cancel.is_set():
            raise AgentError(outcome[0] if outcome else "cancelled")
        if not isinstance(payload, dict) or payload.get("status") != "SUCCESS" or code:
            terminal = payload if isinstance(payload, dict) else {}
            diagnostic = diagnostics.decode("utf-8", errors="replace") + str(
                terminal.get("error", "")
            )
            raise AgentError(failure(diagnostic, terminal.get("finished_reason", "")))
        return payload.get("structured_output")


def terminate(process):
    if process.poll() is not None:
        return
    try:
        poc.terminate_process_tree(process)
    except (OSError, subprocess.SubprocessError):
        if process.poll() is None:
            process.kill()
