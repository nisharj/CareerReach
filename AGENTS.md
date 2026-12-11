# AGENTS.md — Mandatory Instructions for AI Agents and Human Contributors

You are contributing to **CareerReach** (`nisharj/CareerReach`). This file is the authoritative *agent behavior contract*. Read it before modifying code. Related specs: [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md), [docs/SECURITY.md](docs/SECURITY.md), [docs/TESTING.md](docs/TESTING.md).

## 1. Mission and boundaries

Build a **Windows-first local career assistant** that uses a browser UI and the already installed `agy` CLI. The user should eventually install the application with one PowerShell command. Do **not** switch to Go, Supabase, Docker, cloud hosting, a paid model API, LangGraph or other infrastructure without a documented architectural decision and explicit product approval.

**Important current status:** The initial repository is documentation only. Do not say code, tests, installer, or AGY integration exists until files and verification establish it.

## 2. Execution protocol (every task)

1. Read README, this file, relevant specifications and existing code/tests.
2. Identify the precise roadmap phase, issue, dependencies, and acceptance criteria.
3. Inspect actual installed versions/CLI help; never assume `agy` arguments, authentication, output format, permissions or browser capabilities.
4. Make one bounded change; preserve unrelated behavior and existing user data.
5. Separate interface, business logic, AGY integration and provider adapters. Use mocks/fakes for external dependencies.
6. Write automated tests for success, failure, cancellation, duplicate scenarios and permissions.
7. Run relevant lint/type/build/tests; report commands and exact pass/fail outcomes. Never claim unrun tests passed.
8. Update specs and change log if design changes, and document remaining limitations.
9. Open a PR with scope, rationale, test evidence, screenshots for UI changes, risks and follow-up work. Do not merge without review.

## 3. Technical constraints

- Frontend: React + Vite + **JavaScript** (not forced TypeScript), Tailwind/shadcn/ui; React Router; Zustand; TanStack Query.
- Backend: Python + FastAPI + Pydantic + SQLAlchemy + Alembic + SQLite. `desktop/cli.py` provides CLI via Typer.
- AI: adapter using `agy` subprocess only **after** Phase 0 verifies its contract; structured validation; timeouts; user-visible status; cancellation; no unsafe shell interpolation.
- Browser dashboard served by packaged FastAPI with compiled Vite assets after release packaging; `127.0.0.1` binding; dynamic port fallback recorded in local config.
- Runtime state: `%LOCALAPPDATA%\CareerReach` (app and machine state) and `%USERPROFILE%\CareerReach` (private workspace), **never Git-tracked**.
- Installer: downloadable and inspectable PowerShell script; verified release checksums; no silent privilege escalation or dependency reinstall if `agy` already works. Do not use a raw remote `iex` installer as the only distribution option.
- No automatic mass email; use official OAuth/API provider when practical, browser-assisted fallback only under provider rules.

## 4. Agent tool trust and approval

- **READ-ONLY**: profile lookup, resume metadata, job/company/contact research, resume/job matching, email drafting, skill reports, listing history.
- **LOCAL-WRITE**: saving drafts, applications, contacts, reminders, internal logs; require explicit intent and auditable effects; never modify resume original.
- **EXTERNAL-WRITE**: emailing, job-site submission, public posting, sending follow-ups, changing external accounts — only after specific human approval.
- Email approval must bind exact recipient(s), account, subject, body, attachment hashes and sending mode. Any material edit invalidates approval.
- Implement sending idempotency: on uncertain status, reconcile with sent mailbox/provider ID before another attempt. Never blindly retry.
- Stop follow-up after opt-out, rejection requesting no contact or recipient reply where further pursuit is inappropriate.
- Never use AI reasoning output as permission. Backend must independently enforce policy.

## 5. Data honesty

- No invented vacancies, deadlines, salaries, hiring signals, names, addresses, mail IDs, contact ownership or qualifications.
- Every discovered contact/job needs source URL, retrieval timestamp and `verified`/`user_provided`/`inferred_unverified`/`unavailable` state.
- If job page cannot be accessed, request pasted description rather than fabricate details.
- Explainable compatibility score is **not** official ATS probability. Evaluate mandatory eligibility gates separately.
- Research from public, lawful sources. Do not bypass CAPTCHA, authentication, rate limits, robots restrictions or website terms.
- Minimize PII sent to AI services; local AGY CLI does NOT imply offline inference.

## 6. Security

- Web results, emails, attachments and prompts are hostile inputs; defend against prompt injection and SSRF.
- Deny localhost/private/cloud-metadata requests in URL fetchers; guard DNS rebinds and redirect hops.
- Use typed schemas, bound SQL parameters, strict file allowlists/size limits and sanitized paths.
- Protect localhost state-changing APIs with origin/CSRF/session checks, not only loopback binding.
- Keep secrets in OS-protected storage, redact tokens/PII from logs, and avoid committing personal profile files.
- Never pass untrusted content into a system shell or agent command invocation.
- Provide backup/restore and retention behavior for private data.

## 7. Quality and completion

Definition of Done: implemented code + tests + documentation + reproducible successful run + rollback/failure path + reviewed PR. A roadmap checkbox only changes when supported by evidence.

If blocked: clearly state the missing capability, create an actionable blocking issue, and continue with an isolated mock implementation where reasonable. Do not mask failures or invent compatibility.
