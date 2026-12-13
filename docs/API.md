# HTTP and Event Contracts (v0.1)

The local API uses `http://127.0.0.1:<selected-port>/api/v1`. Responses include `request_id`, `data`, and `error`. Success returns `error: null`. An error returns `data: null` and an object with `code` and `message`. The same request ID appears in `X-Request-ID`.

## Implemented diagnostics and session

| Method | Path | Behavior |
| --- | --- | --- |
| GET | `/api/v1/health` | Public liveness with `status: "ok"`. The launcher can request proof of server ownership with a fresh challenge. |
| GET | `/api/v1/ready` | Public readiness with `status: "ready"` after a database and schema check. Returns 503 if storage is unavailable. |
| POST | `/api/v1/session` | Returns an in-memory session token and CSRF token. Requires the exact dashboard Origin, `X-CareerReach-Client: dashboard`, and the launcher-issued secret in `X-CareerReach-Launch`. |
| GET | `/api/v1/system` | Requires `X-CareerReach-Session` and returns application version, bound port, database engine, and whether live sending is enabled. |

The service accepts the exact Host `127.0.0.1:<selected-port>`. Cross-origin requests are rejected and cross-origin access is disabled. Unsafe API requests require a matching Origin and, after session bootstrap, `X-CareerReach-Session` and `X-CareerReach-CSRF`. Sessions expire on server restart. The dashboard strips the launcher secret from the URL fragment and stores the exchanged session credentials in tab session storage when available. A restart requires reopening from the launcher or using `careerreach url --access`. The local browser security model relies on exact-origin comparison and explicit authorization headers. [MDN same-origin policy](https://developer.mozilla.org/en-US/docs/Web/Security/Defenses/Same-origin_policy) · [OWASP CSRF prevention guidance](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)

## Implemented candidate workspace

| Method | Path under `/api/v1` | Behavior |
| --- | --- | --- |
| GET | `/profile` | Return profile, revision and update time. Fields are null before creation. |
| PUT | `/profile` | Save a validated `{profile, revision}` payload. Use null revision for a new profile. |
| DELETE | `/profile` | Delete the profile with a JSON `{revision}` payload. |
| POST | `/resumes` | Upload one raw PDF or DOCX with `Content-Type: application/octet-stream` and a percent-encoded basename in `X-CareerReach-Filename`. |
| GET | `/resumes` | List resume metadata. |
| GET | `/resumes/{id}` | Return metadata, extracted text and evidence-backed suggestions. |
| GET | `/resumes/{id}/download` | Return the original bytes as an attachment. |
| PATCH | `/resumes/{id}` | Replace display title and tags with `{title, tags}`. |
| PUT | `/resumes/{id}/default` | Select the sole default resume. |
| DELETE | `/resumes/{id}` | Remove the resume record, original bytes and preview. |
| POST | `/resumes/{id}/approve` | Apply explicitly selected suggestion IDs using `{selected, revision}`. Only the values sourced from that resume can be applied. |

Uploads return 201, invalid inputs return 422, oversized uploads return 413, and duplicate documents or stale profile revisions return 409. Deleting a resume leaves previously approved profile edits in place.

## Planned API groups

| Method | Path | Behavior |
| --- | --- | --- |
| GET | `/api/v1/agy/status` | Executable/version/auth test status without secret output |
| POST | `/api/v1/jobs/analyze` | URL or pasted JD: create analysis task |
| POST | `/api/v1/jobs/{id}/match` | Compare against profile/resumes |
| POST | `/api/v1/campaigns` | Campaign draft with recipient list |
| POST | `/api/v1/drafts/generate` | Generate personalized draft task |
| POST | `/api/v1/drafts/{id}/validate` | Quality/duplicate/attachment validation |
| POST | `/api/v1/drafts/{id}/approve` | Approval for exact revision/content digest |
| POST | `/api/v1/drafts/{id}/send` | Idempotent provider request; **reject if not approved** |
| GET/POST | `/api/v1/inbox`, `/api/v1/inbox/sync` | Read/sync career-related messages; no send side effects |
| GET/POST | `/api/v1/applications` | List/create applications |
| PATCH | `/api/v1/applications/{id}` | Allowed state transitions with history |
| GET | `/api/v1/skills/gaps` | Aggregated gap report |
| GET | `/api/v1/briefing` | Daily briefing, generated with data timestamps |
| GET/POST | `/api/v1/reminders` | Manage reminder schedules |
| POST | `/api/v1/assistant/chat` | Create AI task or message |
| GET | `/api/v1/tasks/{id}` | Task state/result/error |
| POST | `/api/v1/tasks/{id}/cancel` | Cancel pending/running task |
| GET | `/api/v1/tasks/{id}/events` | SSE task event stream |
| GET | `/api/v1/activity` | Filterable audit log |
| POST | `/api/v1/backups` | Create verified archive |

## Task model

`task_id (UUID)`, `type`, `status (queued/running/awaiting_approval/completed/failed/cancelled)`, `created_at`, `started_at`, `finished_at`, `progress_summary`, `result`, `error_code` and `cancellation_requested`.

SSE named events: `task.started`, `task.progress`, `task.result`, `task.error`, `task.completed`, `task.cancelled`, `task.awaiting_approval`. Emit JSON `task_id`, `event_id`, `timestamp`, `payload`. On reconnect, use `Last-Event-ID` to replay available events or fetch current task state.

## Immutable approval contract

Approval record must bind: `draft_id`, `revision`, `recipient_address`, `sender_account_id`, `subject_hash`, `body_hash`, `attachment_sha256_list`, `explicit_user_confirmed_at`, `expires_at`. An edit invalidates approval. External sending verifies immutable match transactionally. Provider message ID and idempotency key recorded.

## Research quality model

Shared resource fields: `source_url`, `retrieved_at`, `last_verified_at`, `verification_state`, `source_type` and `confidence_reason`. Verification enum: `publicly_verified`, `user_provided`, `inferred_unverified`, `unavailable`. Do not call an inferred email address verified.

## HTTP security

Workspace reads require a local session. Writes also require the exact Origin and CSRF token. API responses are marked `no-store`. Profile validation uses the Pydantic contracts in `backend/workspace_schemas.py`.

## Resume-first onboarding

- `GET /api/v1/onboarding` returns completion, current stage, draft, evidence, field states, follow-up questions, completeness and the default resume. Completeness measures the seven onboarding prompts and is independent of work experience or salary expectations.
- `POST /api/v1/onboarding/start` accepts an existing uploaded `resume_id` or null for manual entry.
- `POST /api/v1/onboarding/analyze` accepts `{revision}` and runs local extraction for the selected document. `PUT /api/v1/onboarding` accepts `{revision, stage, profile}` and persists a validated draft.
- `POST /api/v1/onboarding/confirm` requires `{revision, profile, confirmed: true}` and the review stage. Revision mismatches return 409.
- Resume detail reports each proposed update with its source text, status and comparison revision. Approval uses that revision and rejects multiple proposed values for the same scalar.

## Phase 3 assistant endpoints

- `GET /api/v1/agy/status?usage=true` probes the installed version, account status, supported model IDs and allowlisted quota fields. `GET/PUT /api/v1/agy/settings` reads or saves online consent, model, timeout, context defaults and concurrency. `POST /api/v1/agy/test` queues the synthetic guarded inference check.
- `GET/POST /api/v1/conversations` lists or creates conversations. `GET/PATCH/DELETE /api/v1/conversations/{id}` reads, renames or deletes one. `GET/POST /api/v1/conversations/{id}/messages` reads turns or queues a user turn with a category, model and context flags. Active conversations cannot be deleted.
- `GET /api/v1/agent/history` supports status, category, date and search. `GET /api/v1/agent/tasks/{id}/stream` uses authenticated SSE with current snapshots on connect. `POST /api/v1/agent/tasks/{id}/cancel` or `/retry` uses the same Origin/session/CSRF controls as other writes.
- `POST /api/v1/onboarding/analyze` accepts optional `online_consent: true`. Local analysis is the default. A failed or cancelled AI attempt leaves the document and existing profile intact and returns a local draft.

## Phase 4 discovery

- `GET/POST /api/v1/discovery/sources` lists adapter capabilities and registers a company-linked board, public page or feed.
- `POST /api/v1/discovery/search` starts a task with structured filters and one to ten source IDs. `GET /api/v1/discovery/tasks` lists recent tasks. A task exposes status, authenticated `/stream`, `/results`, and `POST /cancel`.
- `GET /api/v1/jobs`, `/companies`, `/startups`, `/contacts`, and `/opportunities` list the local directory with filters, pagination and sorting. Jobs, companies, contacts and opportunities expose details and PATCH. Manual company and contact creation use POST on the collections. Contacts support DELETE. `POST /jobs/{id}/refresh` and `POST /companies/{id}/research` schedule registered-source requests.
- `GET /api/v1/research/evidence/{id}` returns a single attributable source claim. `GET /api/v1/discovery/summary` returns current workspace counts and recent research.
- `POST /api/v1/discovery/plan` uses the guarded assistant consent and task checks. `GET /api/v1/discovery/plan/{id}` returns validated suggested filters. Normal search still requires an explicit request with registered source IDs.
