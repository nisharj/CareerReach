# Project status

Phase 1 (Application Foundation) is implemented and verified locally on Windows. The roadmap completion gate includes PR review and remote CI. Phase 2 has not started.

## Phase 1 foundation

- **CR-002** delivers the React/Vite dashboard, responsive navigation for the finalized modules, light and dark themes, a real service-status overview, and settings. Career modules are placeholders.
- **CR-003** delivers the FastAPI factory, versioned health, readiness and system routes, request IDs, exact Host and Origin checks, and process-scoped session and CSRF credentials.
- **CR-004** delivers the private SQLite workspace, SQLAlchemy connection and transaction handling, WAL and foreign-key settings, and Alembic revision `0001` for system settings.
- **CR-005** delivers the default Typer launcher plus `web`, `doctor`, `version`, `status`, and `url`. The first launcher runs in the foreground and other launches reuse the verified server. Ctrl+C shuts down the server.
- Windows CI is configured to run locked development setup, Ruff, pytest, Vitest, the production build, and Playwright in Edge.

## Verified locally

| Command | Result |
| --- | --- |
| `.\scripts\setup-dev.ps1` | Locked uv and npm setup completed with Python 3.11 and Node.js 20.19.6. The production build completed with Vite 6.4.6. |
| `uv run --locked --no-sync ruff check backend desktop tests/test_foundation.py` | Passed. |
| `uv run --locked --no-sync pytest -q` | 29 passed, 1 skipped by live AGY opt-in. Starlette emitted one TestClient deprecation warning. |
| `$env:CAREERREACH_LIVE_AGY = '1'; uv run --locked --no-sync pytest -q -m live_agy --tb=short` | 1 failed, 29 deselected. The guarded turn returned `ERROR`, and a diagnostic retry found quota-related output. [AGY follow-up](https://github.com/nisharj/CareerReach/issues/2). |
| `npm.cmd --prefix frontend test` | 2 Vitest API tests passed. |
| `npm.cmd --prefix frontend run test:e2e` | 2 tests passed in Edge against the built dashboard. |
| `.\scripts\start-dev.ps1 -NoBrowser` | Printed a verified loopback URL. Ctrl+C emitted the shutdown event, removed the instance record, and preserved the workspace database. |
| `uv run --locked --no-sync careerreach doctor` | Reported CareerReach 0.1.0, SQLite 3.42.0, a dashboard build, and AGY 1.5.29. |

The regression suite covered the Phase 0 checks, foreign keys and WAL, migration forward and downgrade on temporary data, rollback and persistence, forbidden origins, missing session or CSRF credentials, occupied ports, stale records, and duplicate launches. [Light overview](screenshots/careerreach-overview.png) · [Dark settings](screenshots/careerreach-settings-dark.png)

## Phase 0 evidence and deferred work

- **CR-001** established the [AGY contract](AGY_COMPATIBILITY.md). The launcher invokes only the read-only version check. CR-006 and production task orchestration belong to Phase 3.
- **CR-007** established the [approval-digest and idempotency proof of concept](../scripts/phase0_email_poc.py). Live sending remains disabled.
- **CR-008** established packaging and browser feasibility in the [decision log](DECISIONS.md). Release packaging and the end-user installer belong to Phase 11.

Phase 2 can build on the validated foundation after the review gate. Its first domain migration is expected to add profile and resume data.
