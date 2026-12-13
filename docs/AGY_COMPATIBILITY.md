# AGY CLI Compatibility — Phase 0 Verified Contract

**Verified locally on Windows against installed `agy.exe` `1.5.29` (2026-12-11).** All personal/account identifiers are redacted. Do not assume unprobed flags; re-run [`scripts/phase0_agy_poc.py`](../scripts/phase0_agy_poc.py) when upgrading `agy`.

## Summary matrix

| Property | Observed result | Evidence | Decision |
| --- | --- | --- | --- |
| Installed version | `1.5.29` | `agy --version` (exit `0`) | Pin minimum supported behavior check in `doctor` |
| Binary path | `%LOCALAPPDATA%\agy\bin\agy.exe` | `where.exe agy` | Discover via `PATH` or explicit settings override |
| Non-interactive invocation | `agy -p "<prompt>" --output-format text\|json\|stream-json` | Probed all 3 formats (`exit 0`) | Use `-p` with `--output-format stream-json` |
| Streaming | NDJSON lines: `init`, `step_update` (`text_delta`, `tool`, `finish`), `result` | Verified `stream-json` stdout lines | Stream `step_update` to SSE; require terminal `result` |
| Multi-turn / reuse | `--input-format stream-json` (`{"event":"user","message":{"content":"..."}}`) & `--conversation <uuid>` | Verified 2-turn stdin session + `--conversation` resume | Use `--conversation` or stdin `stream-json` when multi-turn needed |
| Structured output | `--json-schema` (inline JSON or file path) populates `result.structured_output` | Verified in `json` and `stream-json` modes | Enforce schema via `--json-schema` + Python Pydantic re-validation |
| Model & effort flags | `agy models` lists `gemini-4-hydrogen-{low,medium,high,xhigh}`; `--effort none` conflicts with `gemini-4-hydrogen-low` (`exit 1`) | Probed `agy models` and `--effort none` conflict | Omit `--effort` when model suffix already encodes effort |
| Authentication & quota | `agy login --status` (`exit 0`, Google OAuth); `agy usage --json` (`exit 0`, quota buckets) | Probed `login --status` and `usage --json` | Use `login --status` and `usage --json` in `doctor`; redact email |
| Skills discovery | `.agents/skills/<name>/SKILL.md` loads **only** when `.git` exists and `SKILL.md` starts with YAML `name`/`description` frontmatter | Probed temp git repo vs current non-git repo | Initialize `.git` and add frontmatter before relying on project skills |
| ACP server | `agy acp --stdio` responds to JSON-RPC `initialize` (`protocolVersion: 1`, `Antigravity ACP Server 1.5.29`) | Probed `acp --stdio` `initialize` | Keep `-p --output-format stream-json` as primary adapter; ACP optional |
| Permissions & sandbox (**Critical**) | On Windows, default `request-review` and `--sandbox` still execute `run_command` and `write_file` (even outside `cwd`); `--mode plan` is ignored with `--disable-slash-commands` and writes artifacts | Probed temp `cwd` + outside `cwd` write + `run_command` | Enforce defense-in-depth: isolated temp `.git` `cwd`, `--settings` `permissions.deny`, `.agents/hooks.json` `PreToolUse` deny-all, `stdin=DEVNULL`, `--disable-slash-commands` |
| Timeouts & cancellation | `--print-timeout 50ms` returns exit `3` (`finished_reason: "print_timeout"`, `AGY_ERROR` on stderr); `CREATE_NEW_PROCESS_GROUP` + `taskkill /PID <pid> /T /F` terminates process tree cleanly | Probed timeout exit `3` and mid-stream `taskkill /T /F` | Use `CREATE_NEW_PROCESS_GROUP` + `taskkill /T /F` + `--print-timeout` |

## Observed command & flag reference (`agy.exe 1.5.29`)

### Subcommands probed

- `agy --version` -> `1.5.29` (exit `0`)
- `agy login --status` -> `Signed in as <REDACTED_EMAIL> (Google OAuth).` (exit `0` when signed in; help states exit `1` otherwise)
- `agy models` ->
  - `gemini-4-hydrogen-high` (`Gemini 4 Hydrogen (High)`)
  - `gemini-4-hydrogen-xhigh` (`Gemini 4 Hydrogen (XHigh)`)
  - `gemini-4-hydrogen-medium` (`Gemini 4 Hydrogen (Medium)`)
  - `gemini-4-hydrogen-low` (`Gemini 4 Hydrogen (Low)`)
- `agy usage --json` -> JSON object containing `status: "SUCCESS"` and `command.data.groups[].buckets[]` (`window`, `remaining_fraction`, `reset_time`)
- `agy conversations`, `agy agent`/`agents`, `agy acp`, `agy mcp`, `agy plugin`, `agy changelog`, `agy install`, `agy login`, `agy logout`, `agy mic-serve`, `agy remote-control`, `agy update`, `agy help`

### Observed exit codes & error shapes

- `0`: Turn or command succeeded (`status: "SUCCESS"`).
- `1`: Runtime/validation failure (e.g., invalid `--model`, conflicting `--model` + `--effort`, invalid `--input-format` payload). With `--output-format json`, emits JSON with `"status": "ERROR"` and `"finished_reason": "error"` on stdout plus details on stderr.
- `2`: Unknown CLI flag (`flags provided but not defined: ...`).
- `3`: `--print-timeout` exceeded (`"finished_reason": "print_timeout"`, `"status": "ERROR"` on stdout and `AGY_ERROR: {...}` JSON line on stderr).

### Verified `stream-json` output event contract

Each stdout line is a single JSON object with `"event"`:

1. `{"event": "init", "conversation_id": "<uuid>", "init": {"model": "...", "cwd": "...", "tools": [...], "permission_mode": "request-review", ...}}`
2. `{"event": "step_update", "step_update": {"conversation_id": "<uuid>", "step_index": 0, "state": "DONE", "step_type": "user_input"}}`
3. `{"event": "step_update", "step_update": {"conversation_id": "<uuid>", "step_index": 1, "state": "ACTIVE"|"DONE", "step_type": "agent_response", "text_delta": "...", "duration_seconds": ..., "usage": {...}}}`
4. `{"event": "step_update", "step_update": {"conversation_id": "<uuid>", "step_index": 2, "state": "ACTIVE"|"DONE"|"ERROR", "step_type": "tool", "tool_name": "...", "tool_info": {...}}}`
5. `{"event": "step_update", "step_update": {"conversation_id": "<uuid>", "step_index": 2, "state": "DONE", "step_type": "finish", ...}}`
6. `{"event": "result", "result": {"conversation_id": "<uuid>", "status": "SUCCESS"|"ERROR", "response": "...", "structured_output": {...}, "duration_seconds": ..., "num_turns": 1, "usage": {...}}}`

### Verified `--input-format stream-json` stdin contract

Requires `--output-format stream-json`. Each stdin line must be an NDJSON object with `"event": "user"`:

```json
{"event":"user","message":{"content":"Your prompt text"}}
```

Other tested event names (`"user_input"`, `"message"`, `"user_message"`) were ignored with `warning: ignoring unsupported stream input message event "..."`. Passing `"message"` as a string fails decoding (`StreamInputUserMessage`).

## Security findings and mandatory wrapper guards

1. **Default tool execution in `-p` mode on Windows:** Even without `--dangerously-skip-permissions`, `agy -p` executes `run_command` and `write_file` (inside `cwd` and outside `cwd`) under default `permission_mode: "request-review"`, and `--sandbox` still executes `run_command` on Windows.
2. **`--mode plan` caveats:** Combining `--mode plan` with `--disable-slash-commands` emits `warning: --mode plan has no effect while slash command expansion is disabled.` Without `--disable-slash-commands`, `--mode plan` still allows writing plan artifacts to `~/.gemini/antigravity-cli/brain/...`.
3. **Verified tool lockdown (`--settings` + `PreToolUse` hook):**
   - Passing `--settings '{"allowNonWorkspaceAccess":false,"permissions":{"deny":["command(*)","write_file(*)","edit_file(*)","read_file(*)",...]}}'` deterministically blocks matched tool invocations with `TOOL_ERROR: Permission denied ... Matches user-configured deny rule.` (Note: rule patterns require argument globs such as `write_file(*)`, not bare `"write_file"`.)
   - Creating a temporary `.git`-rooted sandbox directory containing `.agents/hooks.json` with a `PreToolUse` `matcher: "*"` command returning `{"decision":"deny","reason":"..."}` deterministically blocks external/filesystem/shell tool calls with `TOOL_ERROR: tool call denied by pre-tool hook`. **Important Phase 0 discovery:** `--json-schema` uses an internal `finish` step (`toolCall.name == "finish"`), which `matcher: "*"` also intercepts; denying `finish` causes `structured_output` to return `null` and exit `1`. The `PreToolUse` hook must explicitly return `{"decision":"allow"}` only for `finish` and `{"decision":"deny"}` for every other tool.
   - Note that `PreToolUse` user/workspace hooks fail open if the hook script itself crashes; therefore CareerReach's AGY adapter **must** combine `--settings` deny rules + `PreToolUse` deny hook (allowing only `finish`) + isolated temp `cwd` + `stdin=subprocess.DEVNULL` + `--disable-slash-commands` + strict `--json-schema` + Pydantic validation.
4. **Prompt baseline token overhead:** Even with `--disable-slash-commands`, `agy -p` includes ~11k–12.5k system/tool input tokens per fresh session. Multi-turn `--input-format stream-json` or `--conversation` hits prompt caching (`cache_read_tokens`).
5. **`.agents/skills/careerreach/SKILL.md` status:** Currently lacks YAML frontmatter (`name`, `description`) and the repository has no `.git` directory yet, so `agy` does not currently auto-load it.

## Phase 0 blockers / follow-ups for Phase 1 & Phase 3

- **Python packaging / tooling environment:** Global Python `3.11.5` has `fastapi`, `sqlalchemy`, `pydantic`, `typer`, `APScheduler`, `PyPDF2`, `pdfplumber`, `python-docx`, `pywin32`, `pystray`, `google-api-python-client`, `google-auth`, and `pytest`, **but lacks `alembic`, `pyinstaller`, `playwright`, and `ruff`** globally (verified via `uv` isolated venv install in Phase 0 spike). Phase 1 must create a project-managed `.venv` / `pyproject.toml` locking all runtime and dev dependencies.
- **Playwright browser choice (CR-008):** `playwright 1.66.0` failed when launching default `bundled_chromium` because `%LOCALAPPDATA%\ms-playwright` had `chromium-1255` instead of `1259`, whereas `channel="msedge"` and `channel="chrome"` both succeeded cleanly. Windows builds should prefer `channel="msedge"` (preinstalled on Windows) with fallback to `channel="chrome"` or explicit user-triggered `playwright install chromium`.
- **PyInstaller spike (CR-008):** Verified `--onedir` PyInstaller `6.22.3` bundling FastAPI + Uvicorn + static HTML (`29.5 MB`), launching on `127.0.0.1` ephemeral port and serving `/api/v1/health` + `/`.
- **PoC and tests:** Implemented [`scripts/phase0_agy_poc.py`](../scripts/phase0_agy_poc.py) and [`tests/test_phase0_agy_poc.py`](../tests/test_phase0_agy_poc.py).

## Phase 3 verification on Windows

Installed version `1.5.30` reported the known flags, authenticated status, and the four Hydrogen model IDs. Both the opt-in Phase 0 live smoke and the Phase 3 fixed synthetic probe failed. The Phase 3 probe classified the failure as quota-related and the usage probe reported zero remaining. Successful live inference, live streaming, multi-turn context and native tool-denial verification remain open under [issue #2](https://github.com/nisharj/CareerReach/issues/2).

The production assistant uses only guarded `stream-json` execution with a JSON schema and validates the terminal structured payload again. Plain responses render from the validated structured answer. Local history rebuilds context for each turn. The Phase 0 format and native conversation findings remain historical evidence.

## Phase 4 guard regression

A guarded synthetic check clears an earlier process approval before probing the CLI. A failed check keeps normal candidate inference gated. Live acceptance remains tracked in [issue #2](https://github.com/nisharj/CareerReach/issues/2).
