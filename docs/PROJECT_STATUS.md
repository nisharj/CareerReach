# Project status

Phase 1 is merged in [PR #1](https://github.com/nisharj/CareerReach/pull/1). The Phase 2 workspace and resume-first onboarding are merged in [PR #3](https://github.com/nisharj/CareerReach/pull/3) and [PR #4](https://github.com/nisharj/CareerReach/pull/4).

## Phase 3 assistant

The assistant adds AGY diagnostics and a guarded inference check, opted-in career context, persisted chat, authenticated streaming, cancellation and action history. Resume analysis offers per-document online consent and preserves the local fallback. A user can defer onboarding and open the dashboard without losing saved progress. Migration `0004` preserves earlier records.

**Live acceptance remains partial.** AGY 1.5.30 was installed and authenticated. Usage reported zero remaining quota, but the isolated dashboard's guarded synthetic inference test returned a successful structured status on 2026-12-13. Because that conflicts with the usage result, do not treat live readiness as stable. The quota error message was verified with a deterministic mocked quota response; no live quota error occurred. The privacy regression test confirms profile and resume context is not passed to AGY after a failed guard. Native tool denial and live process-cancellation behavior remain unverified, so [issue #2](https://github.com/nisharj/CareerReach/issues/2) stays open.

Windows local checks passed for `ruff check backend desktop tests`, the Vite production build, and the backend suite (`80 passed, 1 live AGY opt-in skipped`) with the existing Starlette TestClient deprecation warning. Vitest passed three tests, including split SSE frame parsing.

All eight Edge regression scenarios passed against isolated synthetic workspaces, including dashboard status, profile/resume workflows, onboarding, assistant cancellation/recovery and consent-gated resume analysis. [Phase 3 screenshots using a deterministic test provider](screenshots/phase3/)

## Resume-first onboarding follow-up

New users can upload a resume or start manually, see the automatically analyzed draft, complete relevant questions and confirm the edited profile. The workspace keeps the stage and saved draft across restarts. Returning users go directly to the dashboard. Later uploads compare source facts against the saved profile and bind any approval to that revision.

Migration `0003` preserves existing profiles, resumes and system settings. Local extraction recognizes supported plain-text headings, labels and structured entries. Complex layouts and image-only resumes may require manual edits. Tests exercise unavailable, quota-limited and invalid-output provider fallback with fakes. The application has no live AGY provider configured for onboarding.

Local Windows checks passed. Ruff passed with `uv run --locked --no-sync ruff check backend desktop tests/test_foundation.py tests/test_workspace.py`. Pytest reported 50 passed and one live AGY opt-in skip with `uv run --locked --no-sync pytest -q`, plus the existing TestClient deprecation warning. The frontend reported 2 Vitest tests, a successful Vite production build, and 6 Playwright tests in Edge with `npm.cmd --prefix frontend test`, `npm.cmd --prefix frontend run build`, and `npm.cmd --prefix frontend run test:e2e`.

[Upload](screenshots/onboarding/01-upload.png) · [Analysis](screenshots/onboarding/02-analyze.png) · [Questions](screenshots/onboarding/03-questions.png) · [Review](screenshots/onboarding/04-review.png)

## Phase 2 candidate workspace

- Profile CRUD persists contact details, education, skills, projects, experience, certifications, links and career preferences. Revision checks prevent stale writes.
- The resume library keeps multiple PDF or DOCX originals, tags, one optional default, text previews and document metadata in the private workspace database. It supports authenticated downloads and explicit deletion.
- Deterministic extraction suggests labeled emails, comma-separated skills and supported web links. Users review the source text and choose which suggestions to apply. Scanned PDFs can be stored, but need manual entry when they have no selectable text. OCR is outside this phase.
- Launcher-issued access links protect personal data from clients that only spoof browser headers. Reopen the dashboard from the launcher after a server restart. See [session and upload controls](SECURITY.md).

### Phase 2 verification

| Command | Result |
| --- | --- |
| `.\scripts\setup-dev.ps1` | Locked uv/npm setup and Vite 6.4.6 production build passed on Windows. |
| `uv run --locked --no-sync ruff check backend desktop tests/test_foundation.py tests/test_workspace.py` | Passed. |
| `uv run --locked --no-sync pytest -q` | 45 passed, 1 live AGY test skipped, and 1 Starlette TestClient deprecation warning. |
| `npm.cmd --prefix frontend test` | 2 API tests passed. |
| `npm.cmd --prefix frontend run test:e2e` | 4 Edge tests passed, including candidate workspace and locked-session coverage. |

Backend tests also exercised upgrade from revision `0001`, preservation of system settings and candidate data across restart, duplicate and concurrent writes, unsafe upload rejection, and authorization before download or profile changes. [Profile screenshot](screenshots/phase2/careerreach-profile.png) · [Resume review screenshot](screenshots/phase2/careerreach-resume-review.png)

## Phase 1 foundation

- **CR-002** delivers the React/Vite dashboard, responsive navigation for the finalized modules, light and dark themes, a real service-status overview, and settings. Career modules are placeholders.
- **CR-003** delivers the FastAPI factory, versioned health, readiness and system routes, request IDs, exact Host and Origin checks, and process-scoped session and CSRF credentials.
- **CR-004** delivers the private SQLite workspace, SQLAlchemy connection and transaction handling, WAL and foreign-key settings, and Alembic revision `0001` for system settings.
- **CR-005** delivers the default Typer launcher plus `web`, `doctor`, `version`, `status`, and `url`. The first launcher runs in the foreground and other launches reuse the verified server. Ctrl+C shuts down the server.
- Windows CI is configured to run locked development setup, Ruff, pytest, Vitest, the production build, and Playwright in Edge.

## Phase 1 verification history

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

## Phase 4 discovery

Registered public boards, career pages and feeds supply the Jobs, Companies, Startups, Hiring Contacts and Hidden Opportunities pages. Evidence, saved leads, source refresh and task history persist in migration `0005`. Research runs with structured filters when AGY is unavailable. The optional AGY plan uses the existing consent and guard checks and requires source selection and explicit execution.

Bounded opt-in public verification retrieved 18 Greenhouse postings and 30 Ashby postings. Lever returned HTTP 200 and zero postings on the sampled board. Coverage depends on registered sources, published fields and access permissions. See the [discovery guide](DISCOVERY.md) for adapter coverage, security limits and verification commands.

The [Phase 4 screenshots](screenshots/phase4/) use synthetic test fixtures and show the five discovery pages. The dedicated Edge test exercises the complete saved-lead workflow with AGY unavailable.
