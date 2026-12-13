# Decision Log

| Decision | Status | Reason |
| --- | --- | --- |
| Python + FastAPI backend, not Go | Finalized | Familiarity and AI ecosystem; installer experience independent of language |
| React + Vite + JavaScript frontend | Finalized | Existing skills and easy local dashboard |
| SQLite local authoritative store | Finalized | Private, free, single-user |
| AGY CLI as AI provider | Verified in Phase 0 (`agy 1.5.29`) | Verified `agy -p --output-format stream-json --json-schema`, `--input-format stream-json`, `--conversation`, `login --status`, `usage --json`, `acp --stdio`; must pair `--settings` deny rules + isolated temp `.git` `PreToolUse` deny hook |
| Windows-first, CLI + EXE + one-command install | Finalized target; implementation pending | Mirrors placementOps experience |
| Outgoing emails require exact human approval | Finalized hard policy | Safety, trust and professional reputation |
| Public source evidence for contact discovery | Finalized hard policy | Reliability, privacy and honesty |
| Prefer official provider email API | Proposed (deps verified in Phase 0) | `google-api-python-client`, `google-auth`, `requests-oauthlib`, `win32crypt` DPAPI verified available; `msal` needed if Graph OAuth added |
| Browser-assisted send fallback | Conditional | Only when permitted, reliable and securely tested |
| PyInstaller packaging (`--onedir`) + system Edge (`channel="msedge"`) | Verified in Phase 0 spike | `--onedir` FastAPI+SPA spike built in 60.8s (29.5 MB) and passed HTTP checks; Playwright `channel="msedge"` worked without bundling Chromium |
| Project-managed `.venv` for Phase 1+ | Added in Phase 0 | `alembic`, `pyinstaller`, `playwright`, `ruff` absent in global Python 3.11; `uv` + `.venv` prevents global package drift |
| Phase 1 runtime uses a single same-origin FastAPI server | Implemented | Serves the Vite build and API on loopback. Exact Host and Origin, process-scoped session credentials and CSRF headers guard the browser boundary. |
| Phase 1 launcher owns a foreground process | Implemented | A per-state-directory OS lock avoids duplicates. Socket reservation, fallback port, and authenticated challenge plus readiness handle occupied ports and stale records. Ctrl+C stops the server. |
| Initial SQLite schema contains system settings only | Implemented | Workspace data goes outside the source tree. Apply the Alembic migration transactionally on startup. Domain tables ship with their owning phases. |
| Launcher-issued browser bootstrap secret | Phase 2 | Require possession of a per-process secret plus exact Host and Origin and explicit session/CSRF headers. Keep the secret out of normal CLI output and HTTP URLs. |
| Single SQLite transaction for candidate data and resume bytes | Phase 2 | Avoid path-based document access and partial filesystem writes. Bound bytes and parser work, use text-only previews, and apply only selected extracted facts. |
| Daily 9 AM briefing, 5-day follow-up suggestion, 10 sends/day | Defaults, configurable | Conservative onboarding; not provider quotas |

## Phase 2 enhancement

Use a persisted review draft before the first profile write. Store evidence with extracted fields and bind later updates to the compared profile revision. Ship deterministic local extraction with an opt-in validated provider interface and keep live AGY unconfigured in this phase.

## Phase 3

Use a new process for each guarded inference and rebuild explicitly scoped context from local history. Keep the assistant runtime on structured NDJSON so every completed answer is schema-validated. Keep native tool access disabled. Store paired user and assistant text on task records rather than duplicate private data in an event table. Let the browser reconnect using complete visible state snapshots. Treat the guarded live probe as a per-process capability check.

## Phase 4 discovery

Use deterministic public adapters and explicit source registration. Keep normalized field evidence with each record and preserve user corrections separately. Use bounded local caches and research tasks. Keep AGY planning independent of outbound website requests.
