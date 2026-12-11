"""Phase 0 tests for the AGY CLI PoC adapter, stream parser, redaction, and cancellation."""

from __future__ import annotations

import io
import json
import os
import subprocess
import threading
import time
from pathlib import Path
from unittest.mock import patch

import pytest

import phase0_agy_poc as agy


def test_redact_sensitive_masks_emails_and_tokens() -> None:
    raw = "Signed in as candidate.user@example.com; Authorization: Bearer ya29.abc123SECRET"
    redacted = agy.redact_sensitive(raw)
    assert "candidate.user@example.com" not in redacted
    assert "ya29.abc123SECRET" not in redacted
    assert "<REDACTED_EMAIL>" in redacted
    assert "<REDACTED_SECRET>" in redacted


def test_discover_agy_explicit_and_missing(tmp_path: Path) -> None:
    fake_exe = tmp_path / "agy.exe"
    fake_exe.write_text("", encoding="utf-8")
    assert agy.discover_agy(str(fake_exe)) == str(fake_exe)
    assert agy.discover_agy(str(tmp_path / "missing.exe")) is None


def test_probe_version_and_errors() -> None:
    ok = subprocess.CompletedProcess(["agy", "--version"], 0, stdout="1.5.29\n", stderr="")
    with patch("phase0_agy_poc._run_simple", return_value=ok):
        assert agy.probe_version("agy") == "1.5.29"

    bad = subprocess.CompletedProcess(["agy", "--version"], 1, stdout="", stderr="binary error")
    with patch("phase0_agy_poc._run_simple", return_value=bad):
        with pytest.raises(agy.AgyContractError):
            agy.probe_version("agy")


def test_probe_auth_status_redacts_email() -> None:
    signed = subprocess.CompletedProcess(
        ["agy", "login", "--status"],
        0,
        stdout="Signed in as alice@example.org (Google OAuth).\n",
        stderr="",
    )
    with patch("phase0_agy_poc._run_simple", return_value=signed):
        status = agy.probe_auth_status("agy")
    assert status.signed_in is True
    assert status.auth_method == "google_oauth"
    assert "alice@example.org" not in status.raw_redacted
    assert "<REDACTED_EMAIL>" in status.raw_redacted

    signed_out = subprocess.CompletedProcess(
        ["agy", "login", "--status"], 1, stdout="Not signed in", stderr=""
    )
    with patch("phase0_agy_poc._run_simple", return_value=signed_out):
        out = agy.probe_auth_status("agy")
    assert out.signed_in is False


def test_probe_models_and_usage() -> None:
    models_proc = subprocess.CompletedProcess(
        ["agy", "models"],
        0,
        stdout=(
            "Fetching available models...\n"
            "gemini-4-hydrogen-low\tGemini 4 Hydrogen (Low)\n"
            "gemini-4-hydrogen-high\tGemini 4 Hydrogen (High)\n"
        ),
        stderr="",
    )
    with patch("phase0_agy_poc._run_simple", return_value=models_proc):
        models = agy.probe_models("agy")
    assert [m.model_id for m in models] == ["gemini-4-hydrogen-low", "gemini-4-hydrogen-high"]

    bad_usage = subprocess.CompletedProcess(["agy", "usage", "--json"], 0, stdout="not-json", stderr="")
    with patch("phase0_agy_poc._run_simple", return_value=bad_usage):
        with pytest.raises(agy.AgyContractError):
            agy.probe_usage("agy")


def test_parse_stream_json_line_variants() -> None:
    init_ev = agy.parse_stream_json_line(
        json.dumps({"event": "init", "conversation_id": "c-1", "init": {"model": "gemini-4-hydrogen-low"}})
    )
    assert init_ev.event_type == "init"
    assert init_ev.conversation_id == "c-1"

    tool_err = agy.parse_stream_json_line(
        json.dumps(
            {
                "event": "step_update",
                "step_update": {
                    "conversation_id": "c-1",
                    "step_index": 2,
                    "state": "ERROR",
                    "step_type": "tool",
                    "tool_name": "run_command",
                    "tool_info": {"error": {"type": "TOOL_ERROR", "message": "Permission denied"}},
                },
            }
        )
    )
    assert tool_err.tool_name == "run_command"
    assert tool_err.tool_error == "Permission denied"

    with pytest.raises(agy.AgyContractError):
        agy.parse_stream_json_line("{bad json")

    with pytest.raises(agy.AgyContractError):
        agy.parse_stream_json_line(json.dumps({"hello": "world"}))


def test_build_print_command_enforces_safety_flags() -> None:
    cmd = agy.build_print_command(
        "agy.exe",
        "Extract role",
        json_schema={"type": "object", "properties": {"role": {"type": "string"}}},
    )
    assert cmd[0] == "agy.exe"
    assert "--disable-slash-commands" in cmd
    assert "--output-format" in cmd and "stream-json" in cmd
    assert "--json-schema" in cmd
    assert "--settings" in cmd
    settings_val = json.loads(cmd[cmd.index("--settings") + 1])
    assert "command(*)" in settings_val["permissions"]["deny"]
    assert "write_file(*)" in settings_val["permissions"]["deny"]


class _FakePopen:
    def __init__(self, lines: list[str], returncode: int = 0, delay_per_line: float = 0.0) -> None:
        self.pid = 99999
        self._lines = lines
        self._returncode = returncode
        self._delay = delay_per_line
        self._terminated = False
        self._done = threading.Event()
        self.stdout = self._iter_lines()
        self.stderr = io.StringIO("")
        self.captured_cwd: str | None = None
        self.captured_cmd: list[str] | None = None

    def _iter_lines(self):
        for line in self._lines:
            if self._terminated:
                break
            if self._delay:
                time.sleep(self._delay)
            if self._terminated:
                break
            yield line
        self._done.set()

    def poll(self) -> int | None:
        return self._returncode if (self._terminated or self._done.is_set()) else None

    def wait(self, timeout: float | None = None) -> int:
        self._done.set()
        return self._returncode

    def terminate(self) -> None:
        self._terminated = True
        self._returncode = 1
        self._done.set()

    def kill(self) -> None:
        self.terminate()


def test_prepare_isolated_sandbox_allows_only_finish_tool(tmp_path: Path) -> None:
    import sys

    agy.prepare_isolated_sandbox(tmp_path)
    hook_script = tmp_path / ".agents" / "deny_tools.py"
    assert hook_script.is_file()

    allow_proc = subprocess.run(
        [sys.executable, str(hook_script)],
        input=json.dumps({"toolCall": {"name": "finish", "args": {}}}),
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(allow_proc.stdout)["decision"] == "allow"

    for blocked in ("run_command", "write_file", "read_file", "open_browser_url"):
        deny_proc = subprocess.run(
            [sys.executable, str(hook_script)],
            input=json.dumps({"toolCall": {"name": blocked, "args": {}}}),
            capture_output=True,
            text=True,
            check=True,
        )
        assert json.loads(deny_proc.stdout)["decision"] == "deny"


def test_run_structured_prompt_success_and_sandbox_cleanup() -> None:
    ndjson = [
        json.dumps(
            {"event": "init", "conversation_id": "conv-123", "init": {"model": "gemini-4-hydrogen-low"}}
        )
        + "\n",
        json.dumps(
            {
                "event": "step_update",
                "step_update": {
                    "conversation_id": "conv-123",
                    "step_index": 1,
                    "state": "ACTIVE",
                    "step_type": "agent_response",
                    "text_delta": '{"ok":true}',
                },
            }
        )
        + "\n",
        json.dumps(
            {
                "event": "result",
                "result": {
                    "conversation_id": "conv-123",
                    "status": "SUCCESS",
                    "response": '{"ok":true}\n',
                    "structured_output": {"ok": True},
                    "duration_seconds": 1.2,
                    "num_turns": 1,
                    "usage": {"total_tokens": 50},
                },
            }
        )
        + "\n",
    ]
    fake_proc = _FakePopen(ndjson)
    observed_hook_file = {}

    def _factory(cmd, **kwargs):
        fake_proc.captured_cmd = cmd
        fake_proc.captured_cwd = kwargs["cwd"]
        hooks_path = Path(kwargs["cwd"]) / ".agents" / "hooks.json"
        observed_hook_file["exists"] = hooks_path.is_file()
        observed_hook_file["git_exists"] = (Path(kwargs["cwd"]) / ".git").is_dir()
        return fake_proc

    seen_events: list[str] = []
    res = agy.run_structured_prompt(
        "agy.exe",
        "Return ok=true",
        json_schema={"type": "object", "properties": {"ok": {"type": "boolean"}}},
        on_event=lambda ev: seen_events.append(ev.event_type),
        popen_factory=_factory,
    )
    assert observed_hook_file == {"exists": True, "git_exists": True}
    assert not Path(fake_proc.captured_cwd).exists()  # temp sandbox cleaned up
    assert res.status == "SUCCESS"
    assert res.conversation_id == "conv-123"
    assert res.structured_output == {"ok": True}
    assert seen_events == ["init", "step_update", "result"]


def test_run_structured_prompt_missing_result_raises() -> None:
    ndjson = [json.dumps({"event": "init", "conversation_id": "conv-err"}) + "\n"]
    fake_proc = _FakePopen(ndjson, returncode=1)
    with pytest.raises(agy.AgyContractError):
        agy.run_structured_prompt("agy.exe", "hi", popen_factory=lambda *a, **kw: fake_proc)


def test_run_structured_prompt_cancellation() -> None:
    lines = [
        json.dumps({"event": "init", "conversation_id": "conv-cancel"}) + "\n",
        json.dumps(
            {"event": "step_update", "step_update": {"step_type": "agent_response", "text_delta": "a"}}
        )
        + "\n",
        json.dumps(
            {"event": "step_update", "step_update": {"step_type": "agent_response", "text_delta": "b"}}
        )
        + "\n",
    ]
    fake_proc = _FakePopen(lines, delay_per_line=0.2)
    cancel = threading.Event()

    def _trigger_cancel() -> None:
        time.sleep(0.12)
        cancel.set()

    threading.Thread(target=_trigger_cancel, daemon=True).start()
    with patch("phase0_agy_poc.terminate_process_tree", side_effect=lambda p: p.terminate()) as mock_kill:
        res = agy.run_structured_prompt(
            "agy.exe",
            "long prompt",
            cancel_event=cancel,
            timeout_seconds=10.0,
            popen_factory=lambda *a, **kw: fake_proc,
        )
    assert mock_kill.called
    assert res.cancelled is True
    assert res.status == "CANCELLED"


@pytest.mark.live_agy
def test_live_agy_phase0_smoke() -> None:
    if os.environ.get("CAREERREACH_LIVE_AGY") != "1":
        pytest.skip("Set CAREERREACH_LIVE_AGY=1 to run live AGY CLI smoke test")
    binary = agy.discover_agy()
    assert binary is not None
    assert agy.probe_version(binary)
    auth = agy.probe_auth_status(binary)
    assert auth.signed_in is True
    res = agy.run_structured_prompt(
        binary,
        "Return status='ok' and ready=true without calling any tools.",
        json_schema={
            "type": "object",
            "properties": {"status": {"type": "string"}, "ready": {"type": "boolean"}},
            "required": ["status", "ready"],
            "additionalProperties": False,
        },
        timeout_seconds=35.0,
    )
    assert res.status == "SUCCESS"
    assert res.structured_output == {"status": "ok", "ready": True}
