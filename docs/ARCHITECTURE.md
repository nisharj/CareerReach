# Architecture and Engineering Decisions

## High-level topology

```mermaid
flowchart TD
    User[User: browser / CLI / desktop shortcut] --> Local[127.0.0.1 FastAPI backend]
    Local --> SPA[Embedded React/Vite static frontend]
    Local --> Orch[Task orchestrator + permission layer]
    Orch --> AGY[Installed agy CLI adapter]
    Orch --> Research[Research and public source adapters]
    Orch --> Mail[Email provider adapter]
    Orch --> Resumes[Resume parsing and matching]
    Orch --> Scheduler[Scheduler + notifications]
    Local --> DB[(SQLite + local document storage)]
    Orch --> DB
    Mail --> Approval{Exact approval?}
    Approval -->|No| Draft[Save draft only]
    Approval -->|Yes| Provider[Send via permitted provider]
```

## Phase 1 implementation

`desktop/cli.py` starts or connects to a single local server per state directory. The serving process holds an OS-backed file lock and reserves the loopback socket before starting Uvicorn. It falls back to an OS-selected port and records the endpoint in `config.local.json`. Other invocations verify a fresh challenge and readiness before using the URL. This also handles stale records after forced termination without signaling processes based on a stored PID.

The FastAPI factory serves the compiled Vite dashboard and versioned API on the same origin. API requests enforce the exact Host and Origin, in-memory session authentication and CSRF tokens for protected writes. Health and readiness expose minimal diagnostics. The lifecycle applies private SQLite migrations and disposes the engine on shutdown.

## Phase 2 candidate workspace

The launcher derives a separate browser bootstrap secret from its private instance record. It opens a URL fragment that the dashboard exchanges for process-scoped credentials and removes from the address bar. Plain health, readiness and launcher status remain available without workspace access.

The workspace router validates typed candidate edits and applies reviewed resume suggestions in SQLite write transactions. Resume metadata, original bytes and extracted text are stored atomically in SQLite. A bounded local subprocess extracts text from PDF or DOCX bytes, with a timeout, no shell and no parser diagnostics in server logs. The browser previews text and downloads original files only as attachments.

## Target components

- **Desktop/CLI:** Typer launcher (`careerreach`, `careerreach web`, `doctor`, `status`, `backup`, `update`); process single-instance lock; safe start/stop; optional system tray.
- **Web frontend:** React + Vite + JavaScript; React Router; Tailwind/shadcn; Zustand for UI state and TanStack Query for API server state; SSE stream viewer; background task progress.
- **Backend:** FastAPI REST/SSE, Pydantic DTOs, SQLAlchemy repositories, Alembic migrations, services, authorization and validation middleware.
- **Task orchestration:** durable task status in SQLite; bounded worker concurrency; cancel/timeout; schema-validation of AI output; no free-form AI-to-OS command access.
- **AGY adapter:** executable discovery via `PATH`/configured path; `--version`, `--help` capability probing; serialized input/output/streaming after verification; redact credentials; injectable fake for tests.
- **Research adapters:** official company careers pages/public ATS listings, allowed web research and user-submitted links; normalize facts; store provenance and timestamp; anti-SSRF for user URLs; rate limiting.
- **Contact discovery:** publicly listed professional business contacts only, `verified`/`user_provided`/`inferred_unverified`/`unavailable`; no fictional emails.
- **Email providers:** interface `Draft/Preview/Send/FetchThreads/VerifySent` with OAuth/API preferred; browser automation behind adapter only when permitted. Sending state machine and idempotency in backend.
- **Background:** APScheduler durable jobs; Windows task at logon optional; toast notification when running; missed reminder reconciliation after restart.
- **Storage:** app binaries under `%LOCALAPPDATA%\CareerReach`; user workspace under `%USERPROFILE%\CareerReach`. SQLite is authoritative; profile JSON a portable export/snapshot (never competing source of truth).

## Logical flow: job analysis

1. User submits URL/text; backend validates URL and block-lists unsafe destinations; fetcher retrieves allowed content.
2. Extract visible JD facts; record quoted evidence offsets/source/last-checked; unknown if missing.
3. Build minimal profile context; AGY analyzes using strict schema, never makes claims beyond evidence.
4. Deterministic eligibility hard gates and explained scoring; save job and result transactionally.
5. Frontend displays match, resume recommendation, unknowns and recommended next actions.

## Logical flow: email outreach

```mermaid
stateDiagram-v2
    [*] --> draft
    draft --> validated: quality+recipient+attachment checks
    validated --> awaiting_approval
    awaiting_approval --> approved: user exact approval
    approved --> sending: send intent / idempotency key
    sending --> sent: provider message ID verified
    sending --> uncertain: timeout or ambiguous response
    sending --> failed: definite failure
    uncertain --> sent: reconcile mailbox/provider
    uncertain --> failed: definite non-send
    approved --> draft: any change invalidates approval
    awaiting_approval --> draft: edit
    failed --> draft: new review/retry
```

Backend stores draft digest, recipients, account, subject, body, resume hashes and approval time. `send` requires matching unexpired approval. Never blindly retry `uncertain` status.

## Local security boundary

Do not expose the server on `0.0.0.0` by default; check origin, CSRF and local session authorization. Consider arbitrary browser pages capable of POSTing to localhost unless protected. Treat job URLs, email bodies and agent output as untrusted. Restrict outbound URL schemes and redirects. Do not log PII/auth tokens. No anonymous remote control endpoints.

## Packaging

Compile Vite SPA to static assets; serve through FastAPI. Package Python runtime/assets with PyInstaller; provide Windows startup shortcut/optional Scheduled Task, inspectable PowerShell installer and SHA256 verified GitHub release. Playwright browser binaries may need separate install/runtime and are a release feasibility gate.

## Architecture decision records

- **ADR-001:** Python + FastAPI and React + JavaScript (familiar maintainable stack) over Go, while retaining placementOps-style installer experience.
- **ADR-002:** SQLite only, local workspace, no Supabase/Docker/cloud service.
- **ADR-003:** Existing AGY CLI is the AI integration; exact invocation determined by spike, not guesswork.
- **ADR-004:** Human in the loop required for every external email/job submission; permission checked in backend.
- **ADR-005:** First-party provider email API preferred for reliability where feasible; browser fallback is isolated and optional.
- **ADR-006:** Explicit schema validation and provenance rather than trusting free-form AI responses.

## Resume-first onboarding

On the dashboard the frontend reads the protected onboarding snapshot. The server keeps a revisioned draft, source facts and classifications in SQLite. Confirmation saves the profile and selects the default resume in one transaction. Resume review compares against the saved profile and returns the revision used for that comparison.

The local extractor consumes text from the existing PDF/DOCX parser. The structured extractor interface requires explicit consent and checks schema and source evidence before use. Phase 2 configures only the deterministic extractor. A guarded remote provider can implement the interface in a later phase.

## Phase 3 assistant

The FastAPI router delegates to a bounded task manager and injectable AGY adapter. Each task uses a new guarded subprocess. SQLite is the conversation system of record. The app rebuilds at most four prior turns when history is selected. It does not resume remote AGY conversation IDs, so revoking context or history has meaning on the next turn.

The app selects and validates read-only context before inference. Native AGY tools are denied and the model cannot drive application actions from its reply. Task state and sanitized action names live in SQLite. Authenticated SSE sends visible text snapshots and terminal outcomes, enabling reconnect without duplicated text. Restart marks active work interrupted and does not replay it.

## Phase 4 discovery

A research worker owns adapter selection, network budgets, normalized cache entries, task progress and evidence writes. AGY can draft a typed plan through the existing guarded task manager. The user selects sources and starts the independent discovery task. SSE replays current research progress after browser reconnect. Restart marks running tasks interrupted and preserves committed results.
