# Team Workflow, Git Conventions and Handoff Rules

## Team responsibilities (roles, not named assignments)

- **Product lead:** Priorities, acceptance criteria, scope decisions and demos.
- **Frontend:** React browser UI, state, accessibility, workflows and E2E tests.
- **Backend:** FastAPI, SQLite, migrations, API contracts, scheduler and security.
- **Agent integration:** AGY feasibility, subprocess adapter, prompts, schemas and task orchestration.
- **Research:** sourcing, provenance, safe fetching and deduplication.
- **Email integration:** provider authentication, draft approval, idempotency, reconciliation and inbox.
- **Release/QA:** tests, CI, PyInstaller, Windows packaging and installer checks.

One person can own multiple roles; tasks must still have clear ownership.

## Git rules

- Default branch: `main`; development occurs on topic branches, e.g. `feat/profile`, `feat/agy-adapter`, `docs/architecture`, `fix/email-idempotency`.
- Conventional commits: `feat:`, `fix:`, `docs:`, `test:`, `chore:`, `refactor:`.
- No direct unreviewed pushes to `main` once repository grows. Use PRs referencing issue ID (`Closes #...`).
- PR title describes feature. Body includes problem, implementation, tests with actual command output, screenshots for UI, API/schema impacts, security implications, known limitations and follow-ups.
- Two contributors working in parallel must agree on API contracts before coding. Any breaking API/schema change requires migration and consumer update.

## Issue template expectations

Use: problem, user outcome, phase, dependencies, acceptance checklist, security/privacy considerations, technical notes and tests. Label blockers and avoid assigning impossible deadlines.

## Handoff checklist

- Feature intent and explicit acceptance criteria.
- Current branch/PR and files touched.
- API/data changes and migration status.
- Commands run and test results (including skipped/failing).
- Demo or screenshot (UI).
- Known bugs, risks and next recommended task.

## Communication

Record open architectural questions as ADR updates in `docs/ARCHITECTURE.md`; use GitHub issues for implementation blockers and cross-team dependencies. Do not bury design decisions solely in agent chat logs. The *repository documentation* is shared source of truth.
