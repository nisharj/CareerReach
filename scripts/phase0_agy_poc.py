"""Phase 0 executable proof-of-concept for the installed Antigravity (`agy`) CLI.

Verifies the real `agy.exe` (tested against v1.5.29 on Windows) contract without
assuming unsupported flags, exposing user account identifiers in logs, or
allowing unguarded tool execution during structured analysis.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

DEFAULT_MODEL = "gemini-4-hydrogen-low"
EMAIL_REDACT_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
TOKEN_REDACT_RE = re.compile(
    r"(?i)(bearer\s+|token[\"':=\s]+|api[_-]?key[\"':=\s]+|ya29\.[A-Za-z0-9._-]+)([^\s\"',}]+)?"
)

# Restrictive deny rules verified against `agy` 1.5.29 `--settings` permission checks.
RESTRICTED_SETTINGS: dict[str, Any] = {
    "allowNonWorkspaceAccess": False,
    "permissions": {
        "deny": [
            "command(*)",
            "run_command(*)",
            "write_file(*)",
            "write_to_file(*)",
            "edit_file(*)",
            "replace_file_content(*)",
            "multi_replace_file_content(*)",
            "sed_file(*)",
            "read_file(*)",
            "view_file(*)",
            "list_dir(*)",
            "find_by_name(*)",
            "grep_search(*)",
            "read_url_content(*)",
            "open_browser_url(*)",
            "search_web(*)",
            "browser_subagent(*)",
            "execute_browser_javascript(*)",
        ]
    },
}


def redact_sensitive(text: str) -> str:
    """Redact email addresses and bearer/API token patterns before logging."""
    redacted = EMAIL_REDACT_RE.sub("<REDACTED_EMAIL>", text)
    return TOKEN_REDACT_RE.sub("<REDACTED_SECRET>", redacted)


@dataclass(frozen=True)
class AgyAuthStatus:
    signed_in: bool
    auth_method: str
    raw_redacted: str
    exit_code: int


@dataclass(frozen=True)
class AgyModelInfo:
    model_id: str
    display_name: str


@dataclass(frozen=True)
class AgyStreamEvent:
    event_type: str
    conversation_id: str
    raw: dict[str, Any]
    step_type: str | None = None
    state: str | None = None
    text_delta: str | None = None
    tool_name: str | None = None
    tool_error: str | None = None


@dataclass
class AgyRunResult:
    status: str
    conversation_id: str
    response_text: str
    structured_output: dict[str, Any] | None
    exit_code: int
    duration_seconds: float
    num_turns: int
    usage: dict[str, int]
    events: list[AgyStreamEvent] = field(default_factory=list)
    error: str | None = None
    finished_reason: str | None = None
    cancelled: bool = False
    stderr_redacted: str = ""


class AgyContractError(RuntimeError):
    """Raised when `agy` returns malformed output or violates a contract expectation."""


def discover_agy(configured_path: str | None = None) -> str | None:
    """Locate the `agy` executable via explicit path or PATH lookup."""
    if configured_path:
        candidate = Path(configured_path)
        return str(candidate) if candidate.is_file() else None
    return shutil.which("agy")


def _run_simple(
    binary: str,
    args: list[str],
    timeout_seconds: float = 20.0,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [binary, *args],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_seconds,
    )


def probe_version(binary: str) -> str:
    """Return the installed `agy` semantic version string."""
    proc = _run_simple(binary, ["--version"], timeout_seconds=10.0)
    if proc.returncode != 0:
        raise AgyContractError(
            f"agy --version failed (exit {proc.returncode}): {redact_sensitive(proc.stderr)}"
        )
    version = proc.stdout.strip().splitlines()[0].strip() if proc.stdout.strip() else ""
    if not version:
        raise AgyContractError("agy --version returned empty stdout")
    return version


def probe_auth_status(binary: str) -> AgyAuthStatus:
    """Check `agy login --status` without reading credential files or exposing email."""
    proc = _run_simple(binary, ["login", "--status"], timeout_seconds=15.0)
    combined = redact_sensitive((proc.stdout or proc.stderr).strip())
    method = "unknown"
    if "Google OAuth" in combined:
        method = "google_oauth"
    elif "API key" in combined:
        method = "api_key"
    return AgyAuthStatus(
        signed_in=(proc.returncode == 0),
        auth_method=method,
        raw_redacted=combined,
        exit_code=proc.returncode,
    )


def probe_models(binary: str) -> list[AgyModelInfo]:
    """Parse available models from `agy models`."""
    proc = _run_simple(binary, ["models"], timeout_seconds=20.0)
    if proc.returncode != 0:
        raise AgyContractError(
            f"agy models failed (exit {proc.returncode}): {redact_sensitive(proc.stderr)}"
        )
    models: list[AgyModelInfo] = []
    for line in proc.stdout.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("Fetching "):
            continue
        if "\t" in stripped:
            model_id, display = stripped.split("\t", 1)
            models.append(AgyModelInfo(model_id=model_id.strip(), display_name=display.strip()))
    return models


def probe_usage(binary: str) -> dict[str, Any]:
    """Return parsed `agy usage --json` payload (no PII stored)."""
    proc = _run_simple(binary, ["usage", "--json"], timeout_seconds=20.0)
    if proc.returncode != 0:
        raise AgyContractError(
            f"agy usage --json failed (exit {proc.returncode}): {redact_sensitive(proc.stderr)}"
        )
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise AgyContractError(f"Invalid JSON from agy usage --json: {exc}") from exc
    if not isinstance(data, dict):
        raise AgyContractError("agy usage --json did not return a JSON object")
    return data


def parse_stream_json_line(line: str) -> AgyStreamEvent:
    """Parse one NDJSON line emitted by `agy -p --output-format stream-json`."""
    try:
        obj = json.loads(line)
    except json.JSONDecodeError as exc:
        raise AgyContractError(f"Malformed stream-json line: {exc}") from exc
    if not isinstance(obj, dict) or "event" not in obj:
        raise AgyContractError("stream-json object missing required 'event' field")

    event_type = str(obj["event"])
    conv_id = str(obj.get("conversation_id", ""))
    if not conv_id and event_type in obj and isinstance(obj[event_type], dict):
        conv_id = str(obj[event_type].get("conversation_id", ""))

    step_type = None
    state = None
    text_delta = None
    tool_name = None
    tool_error = None

    if event_type == "step_update" and isinstance(obj.get("step_update"), dict):
        su = obj["step_update"]
        step_type = su.get("step_type")
        state = su.get("state")
        text_delta = su.get("text_delta")
        tool_name = su.get("tool_name")
        tool_info = su.get("tool_info")
        if isinstance(tool_info, dict) and isinstance(tool_info.get("error"), dict):
            tool_error = str(tool_info["error"].get("message", ""))

    return AgyStreamEvent(
        event_type=event_type,
        conversation_id=conv_id,
        raw=obj,
        step_type=step_type,
        state=state,
        text_delta=text_delta,
        tool_name=tool_name,
        tool_error=tool_error,
    )


def prepare_isolated_sandbox(workspace_dir: Path) -> None:
    """Create an isolated git-rooted directory with a fail-closed PreToolUse hook.

    Allows only AGY's internal `finish` step (required by `--json-schema`) while
    denying every filesystem, shell, network, MCP, and browser tool.
    """
    workspace_dir.mkdir(parents=True, exist_ok=True)
    # `.git` marker scopes hierarchical `.agents/` discovery to this temp dir only.
    (workspace_dir / ".git").mkdir(exist_ok=True)
    agents_dir = workspace_dir / ".agents"
    agents_dir.mkdir(exist_ok=True)
    hook_script = workspace_dir / ".agents" / "deny_tools.py"
    hook_script.write_text(
        "import json, sys\n"
        "raw = sys.stdin.read()\n"
        "try:\n"
        "    payload = json.loads(raw or '{}')\n"
        "except Exception:\n"
        "    payload = {}\n"
        "tool_name = (payload.get('toolCall') or {}).get('name', '')\n"
        "if tool_name == 'finish':\n"
        "    print(json.dumps({'decision': 'allow'}))\n"
        "else:\n"
        "    print(json.dumps({'decision': 'deny', 'reason': 'Tools disabled in analysis mode'}))\n",
        encoding="utf-8",
    )
    python_exe = sys.executable or "python"
    hooks_cfg = {
        "careerreach-deny-tools": {
            "PreToolUse": [
                {
                    "matcher": "*",
                    "hooks": [
                        {
                            "type": "command",
                            "command": f'"{python_exe}" "{hook_script}"',
                            "timeout": 5,
                        }
                    ],
                }
            ]
        }
    }
    (agents_dir / "hooks.json").write_text(json.dumps(hooks_cfg), encoding="utf-8")


def terminate_process_tree(proc: subprocess.Popen[str]) -> None:
    """Terminate an `agy` subprocess and any descendants cleanly on Windows/POSIX."""
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=10,
        )
    else:
        proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


def build_print_command(
    binary: str,
    prompt: str,
    *,
    model: str = DEFAULT_MODEL,
    json_schema: dict[str, Any] | None = None,
    print_timeout_seconds: int = 30,
    conversation_id: str | None = None,
    disable_tools: bool = True,
) -> list[str]:
    """Construct an explicit-arg `agy -p` command without shell interpolation."""
    cmd = [
        binary,
        "-p",
        prompt,
        "--output-format",
        "stream-json",
        "--model",
        model,
        "--disable-slash-commands",
    ]
    if print_timeout_seconds > 0:
        cmd.extend(["--print-timeout", f"{int(print_timeout_seconds)}s"])
    if conversation_id:
        cmd.extend(["--conversation", conversation_id])
    if json_schema is not None:
        cmd.extend(["--json-schema", json.dumps(json_schema, separators=(",", ":"))])
    if disable_tools:
        cmd.extend(["--settings", json.dumps(RESTRICTED_SETTINGS, separators=(",", ":"))])
    return cmd


def run_structured_prompt(
    binary: str,
    prompt: str,
    *,
    model: str = DEFAULT_MODEL,
    json_schema: dict[str, Any] | None = None,
    timeout_seconds: float = 35.0,
    conversation_id: str | None = None,
    cancel_event: threading.Event | None = None,
    on_event: Callable[[AgyStreamEvent], None] | None = None,
    popen_factory: Callable[..., subprocess.Popen[str]] = subprocess.Popen,
) -> AgyRunResult:
    """Execute `agy -p --output-format stream-json` safely inside an isolated sandbox."""
    with tempfile.TemporaryDirectory(prefix="cr_agy_") as tmpdir:
        sandbox_dir = Path(tmpdir)
        prepare_isolated_sandbox(sandbox_dir)
        cmd = build_print_command(
            binary,
            prompt,
            model=model,
            json_schema=json_schema,
            print_timeout_seconds=max(5, int(timeout_seconds)),
            conversation_id=conversation_id,
            disable_tools=True,
        )
        creationflags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        proc = popen_factory(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=str(sandbox_dir),
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
        )

        events: list[AgyStreamEvent] = []
        result_payload: dict[str, Any] | None = None
        cancelled = False
        timed_out = False
        start = time.monotonic()

        def _watchdog() -> None:
            nonlocal cancelled, timed_out
            while proc.poll() is None:
                if cancel_event is not None and cancel_event.is_set():
                    cancelled = True
                    terminate_process_tree(proc)
                    return
                if (time.monotonic() - start) > timeout_seconds:
                    timed_out = True
                    terminate_process_tree(proc)
                    return
                time.sleep(0.05)

        wd = threading.Thread(target=_watchdog, daemon=True)
        wd.start()

        assert proc.stdout is not None
        for raw_line in proc.stdout:
            line = raw_line.strip()
            if not line:
                continue
            ev = parse_stream_json_line(line)
            events.append(ev)
            if on_event is not None:
                on_event(ev)
            if ev.event_type == "result" and isinstance(ev.raw.get("result"), dict):
                result_payload = ev.raw["result"]

        stderr_text = proc.stderr.read() if proc.stderr is not None else ""
        exit_code = proc.wait(timeout=10)
        wd.join(timeout=1)

        if cancelled:
            return AgyRunResult(
                status="CANCELLED",
                conversation_id=(result_payload or {}).get("conversation_id", ""),
                response_text="",
                structured_output=None,
                exit_code=exit_code,
                duration_seconds=time.monotonic() - start,
                num_turns=0,
                usage={},
                events=events,
                error="Cancelled by caller",
                finished_reason="cancelled",
                cancelled=True,
                stderr_redacted=redact_sensitive(stderr_text),
            )

        if timed_out and result_payload is None:
            return AgyRunResult(
                status="ERROR",
                conversation_id="",
                response_text="",
                structured_output=None,
                exit_code=exit_code,
                duration_seconds=time.monotonic() - start,
                num_turns=0,
                usage={},
                events=events,
                error=f"Timed out after {timeout_seconds}s",
                finished_reason="timeout",
                stderr_redacted=redact_sensitive(stderr_text),
            )

        if result_payload is None:
            raise AgyContractError(
                f"agy exited ({exit_code}) without emitting terminal 'result' event; "
                f"stderr={redact_sensitive(stderr_text)}"
            )

        return AgyRunResult(
            status=str(result_payload.get("status", "ERROR")),
            conversation_id=str(result_payload.get("conversation_id", "")),
            response_text=str(result_payload.get("response", "")),
            structured_output=result_payload.get("structured_output"),
            exit_code=exit_code,
            duration_seconds=float(result_payload.get("duration_seconds", 0.0)),
            num_turns=int(result_payload.get("num_turns", 0)),
            usage=dict(result_payload.get("usage") or {}),
            events=events,
            error=result_payload.get("error"),
            finished_reason=result_payload.get("finished_reason"),
            stderr_redacted=redact_sensitive(stderr_text),
        )


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="CareerReach Phase 0 AGY capability PoC")
    parser.add_argument("--agy-path", default=None, help="Optional explicit path to agy.exe")
    parser.add_argument(
        "--live-prompt",
        action="store_true",
        help="Also execute a minimal schema-validated non-interactive prompt against AGY",
    )
    args = parser.parse_args(argv)

    binary = discover_agy(args.agy_path)
    if not binary:
        print(json.dumps({"ok": False, "error": "agy executable not found on PATH"}))
        return 1

    version = probe_version(binary)
    auth = probe_auth_status(binary)
    models = probe_models(binary)
    usage = probe_usage(binary)

    summary: dict[str, Any] = {
        "ok": True,
        "binary_found": True,
        "version": version,
        "auth": {
            "signed_in": auth.signed_in,
            "auth_method": auth.auth_method,
            "status_redacted": auth.raw_redacted,
        },
        "models": [{"id": m.model_id, "name": m.display_name} for m in models],
        "usage_groups": [
            {"name": g.get("name"), "buckets": g.get("buckets", [])}
            for g in (usage.get("command", {}).get("data", {}).get("groups", []))
        ],
    }

    if args.live_prompt:
        schema = {
            "type": "object",
            "properties": {"status": {"type": "string"}, "ready": {"type": "boolean"}},
            "required": ["status", "ready"],
            "additionalProperties": False,
        }
        res = run_structured_prompt(
            binary,
            "Return status='phase0_ok' and ready=true without calling any tools.",
            json_schema=schema,
            timeout_seconds=30.0,
        )
        summary["live_prompt"] = {
            "status": res.status,
            "exit_code": res.exit_code,
            "structured_output": res.structured_output,
            "event_count": len(res.events),
            "duration_seconds": res.duration_seconds,
        }

    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
