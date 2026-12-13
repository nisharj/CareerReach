# Implementation Roadmap — Execution Order and Ownership

**Document status:** plan; no tasks marked completed until evidence appears in PRs. **Important:** do not start with EXE packaging as if product modules already exist; first run feasibility probes to avoid rework.

## Workflow rules

Each phase has an owner, issue(s), acceptance criteria, a demo and reproducible tests. Every phase finishes with updated docs and test commands in the PR. A new phase may use mocks for unfinished modules but must not silently bypass blocking dependencies.

| Phase | Deliverables | Exit gate / Definition of Done | Suggested owner |
| --- | --- | --- | --- |
| 0 — Feasibility **(Done)** | Verify real `agy --version/--help`, subprocess invocation, streaming, authentication, email provider options, PyInstaller/Playwright spike | Executable proof-of-concept (`scripts/phase0_agy_poc.py`, `scripts/phase0_email_poc.py`, `tests/test_phase0_*.py`) + documented supported contracts and blockers (`docs/AGY_COMPATIBILITY.md`, `docs/DECISIONS.md`) | Integration lead |
| 1 — Foundation | Repo structure, React/Vite app, FastAPI, SQLite + Alembic, Typer CLI, health/status APIs, config, lint/tests, basic CI | Run dev commands; data survives restart; CI checks green | Platform |
| 2 — Profile & resumes | Profile editor, candidate details, PDF/DOCX extraction, multi-resume management, validation, file metadata | Edit/extract/preview/choose resumes; no personal files committed | Full-stack |
| 3 — AGY assistant | Adapter, minimal context, task queue, SSE progress, cancel, chat history, failure handling, fake agent tests | Validated structured AI result from verified AGY; injectable fake passing tests | Agent |
| 4 — Discovery | Job, startup, company, public contacts, evidence verification, caching, safe URL fetch, hidden opportunity classifications | Sourced results; invalid/unavailable clearly marked; no fake email | Research |
| 5 — Job intelligence | Job URL/JD parser, eligibility hard gates, score explanation, smart resume selection, skill gaps | Deterministic eligibility tests, explainable scoring; correct resume picked | Backend/AI |
| 6 — Outreach | Manual/CSV contact lists, personalized drafts, quality checker, exact approval records, provider sending, attachment and idempotency | Safe email to own test account; unapproved/edited sends rejected; uncertain-send reconciliation | Email/Backend |
| 7 — Application tracking & inbox | Application board/table, state history, duplicate prevention, reply sync/classification, suppression/opt-out, follow-up suggestions | End-to-end tracked application; no duplicate send; opt-out respected | Full-stack |
| 8 — Intelligence | Skill-demand analytics, dashboard statistics, daily briefing, prioritized action suggestions | Evidence-backed insights with no fabricated jobs/replies | Agent/Product |
| 9 — Background | APScheduler, Windows toast, tray, auto-start opt-in, missed reminders recovery | Notification works without open browser while service running; restart recovery tests | Desktop |
| 10 — Hardening | Security review, URL SSRF tests, permissions, integration/E2E, backups/restore, logs/retention, UX polish | Critical test suite passes; no known unauthorized external action path | QA/Security |
| 11 — Release | Compiled frontend, PyInstaller bundle, checksum and install script, GitHub Actions release, uninstall/update, clean Windows test | One published release installs with no dev dependencies and opens dashboard; instructions verified | Release |

## First sprint: concrete issues to open

- **CR-001 [P0] (Verified in Phase 0)**: AGY CLI capability spike (Windows path, version/help, noninteractive prompts, streaming, auth, cancellation). Delivered `docs/AGY_COMPATIBILITY.md`, `scripts/phase0_agy_poc.py`, and `tests/test_phase0_agy_poc.py`.
- **CR-002 [P0]**: Frontend React/Vite JS + Tailwind/shadcn shell, finalized module navigation, empty and error states, and real foundation API calls. Tests can mock the API.
- **CR-003 [P0]**: FastAPI factory, versioned health/readiness/system routes, configuration and consistent errors, exact Host/Origin checks, local session and CSRF protection.
- **CR-004 [P0]**: SQLite SQLAlchemy/Alembic initialization and system settings only. Profile tables begin in Phase 2, jobs in Phase 4, and application tracking in Phase 7.
- **CR-005 [P0]**: Typer default launcher, `web`, `doctor`, `version`, `status`, and `url`. Foreground lifecycle, per-state-directory lock, fallback port and stale-record recovery.
- **CR-006 [P0, Phase 3]**: Fake AGY adapter, task store and SSE protocol. The Phase 1 dashboard foundation can run independently of these components. See [project status](PROJECT_STATUS.md) for verification and review status.
- **CR-007 [P0] (Phase 0 threat-model PoC verified; production OAuth provider pending Phase 6)**: Email threat model and provider feasibility; fake send adapter approval and idempotency tests in `scripts/phase0_email_poc.py` and `tests/test_phase0_email_poc.py` **before real email sending**.
- **CR-008 [P0] (Phase 0 spike verified; release bundling pending Phase 11)**: Windows packaging spike incl. static frontend, PyInstaller `--onedir` (29.5 MB spike) and Playwright `channel="msedge"` runtime choice recorded in `docs/DECISIONS.md` and `docs/DISTRIBUTION.md`.

## Phase 2 work items

- **CR-009 (FR-01)** delivers the private candidate profile, validated CRUD and optimistic revisions, following the CR-003/004 foundation.
- **CR-010 (FR-02)** delivers document upload, metadata, text preview, tags, default selection and deletion. Explicitly selected, sourced suggestions can update the profile through CR-009.
- **CR-011** hardens browser session bootstrap before either endpoint group handles personal data and verifies the candidate workflow on Windows and Edge.

## Dependencies

- CR-001 blocks real AGY integration but not UI and fake adapter development.
- CR-003/004 block persistent application modules.
- CR-007 must pass before implementing production sending.
- CR-008 informs architecture; complete release packaging remains Phase 11.
- Research can operate independently using test fixtures, but real company results must retain sources.

## Definition of Done (all issues)

- Existing API contracts and requirements satisfied or updated via reviewed ADR.
- Happy, unhappy and security/failure path tests added.
- Build/lint/test commands and results recorded in PR.
- UI changes include screenshots; accessibility and empty/loading/error states.
- No personal data, tokens, browser profiles or caches in git.
- No invented completion state; preserve open blockers and follow-up tickets.

## Default delivery cadence

Small vertical slices, ideally one independently reviewable feature per PR. Prioritize functional and safe email drafting + application tracking over ambitious auto-discovery claims. Do not estimate work as guaranteed calendar deadlines; availability and AGY/provider capabilities are unknown.

## Phase 2 onboarding enhancement

Extend CR-009 through CR-011 with resume-first onboarding, progress recovery, revision-bound resume comparison and an evidence-based workspace summary. Validate a migration from `0002`, manual completion, and the consent/fallback contract with fakes. Live AGY integration and orchestration remain deferred.

## Phase 3 delivery

CR-006 adds persistent assistant turns and task state, a guarded adapter, authenticated SSE, application-controlled reads and consent-gated structured extraction. Phase 3 acceptance is split between deterministic Windows/Edge verification and the separate live inference and tool-safety gate tracked in [issue #2](https://github.com/nisharj/CareerReach/issues/2).

## Phase 4 review gate

Deliver registered board, careers page and feed discovery with evidence, saved records and cancellable research progress. Verify the public transport against security regressions, and verify documented adapters with opt-in public tests. General-purpose search coverage is limited to registered seeds. Phase 5 remains separate.
