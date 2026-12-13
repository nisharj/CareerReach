# SQLite Data Model

**Authoritative store:** SQLite under private user workspace. `profile.json` is optional export snapshot, not a second independent source of truth. Use SQLAlchemy models, Alembic migrations, foreign keys ON, WAL where safe and checked backups.

## Phase 1 schema

The launcher opens `%USERPROFILE%\CareerReach\careerreach.db` by default. Startup applies Alembic revision `0001` in an explicit SQLite transaction. The revision creates `settings` for application-owned key/value data, with a unique key, JSON text value, and a UTC timestamp default on insert. Alembic maintains `alembic_version`. Browser appearance preferences live in browser local storage. Future writes to the settings table should explicitly update the timestamp when overwriting a value.

Every SQLAlchemy connection enables foreign keys, WAL and a 5-second busy timeout. `Database.transaction()` commits on success and rolls back on error. Readiness checks the current Alembic head and probes the settings table. For recovery, stop the launcher before copying or restoring the private database. The tested downgrade to base removes the settings table and is for disposable databases.

## Phase 2 schema

Revision `0002` adds `candidate_profile` and `resume_documents` and preserves the Phase 1 `settings` table.

- `candidate_profile` stores one validated JSON profile, an opaque revision and a UTC update time. The JSON contains contact data, education, skills, projects, experience, certifications, links and career preferences. The revision prevents overwriting concurrent edits or applying a stale suggestion review.
- `resume_documents` stores an opaque ID, display title, original basename, MIME type, size, SHA-256, tags, default status, creation timestamp, original BLOB and extracted text. A unique hash prevents duplicate uploads. A partial unique index permits one default. Deleting the default leaves the designation empty until another is selected.

The BLOB and metadata commit together. Keep backups private. Stop the launcher before making or restoring a copy of the workspace database. Restore a known-good backup for rollback of real data. The tested downgrade to revision `0001` drops both Phase 2 tables and is intended for disposable databases. A logical delete removes records from the app and does not securely erase old SQLite pages or backups.

## Planned entity groups

| Entity/table | Important fields / constraints |
| --- | --- |
| `companies` | `id`, `name`, `normalized_domain`, `location`, `industry`, `research_status` |
| `contacts` | `id`, `company_id`, `name`, `role`, `normalized_email`, `verification_state`, `source_id`, `last_verified_at`, `do_not_contact` |
| `jobs` | `id`, `company_id`, `title`, `canonical_url`, `external_id`, `location`, `status`, `posted_at`, `deadline_at`, `last_verified_at` |
| `job_requirements` | `job_id`, `kind`, `value`, `mandatory`, `source_id` |
| `job_matches` | `job_id`, `resume_id`, `score`, `hard_gate_result`, `score_explanation_json`, `created_at` |
| `applications` | `id`, `company_id`, `job_id?`, `contact_id?`, `resume_id?`, `status`, `applied_at`, `notes` |
| `application_history` | `application_id`, `old_status`, `new_status`, `timestamp`, `reason`, `actor` |
| `campaigns` | `id`, `name`, `purpose`, `status`, `created_at` |
| `email_drafts` | `id`, `campaign_id`, `contact_id`, `sender_account_id`, `subject`, `body`, `revision`, `digest`, `state` |
| `email_approvals` | `draft_id`, `revision`, `digest`, `recipient`, `attachment_hashes_json`, `approved_at`, `expires_at`, `approved_by` |
| `email_messages` | `id`, `draft_id?`, `provider_id`, `thread_id`, `direction`, `send_state`, `idempotency_key`, `sent_at`, `received_at` |
| `email_accounts` | `id`, `provider`, `address`, `connection_state`, `credential_reference` (NOT raw tokens) |
| `suppression_list` | normalized address, `reason`, `added_at`, optional source |
| `reminders` | `id`, `application_id?`, `kind`, `due_at`, `status`, `last_fired_at`, `snoozed_until` |
| `notifications` | `id`, `reminder_id?`, `message`, `delivered_at`, `status` |
| `conversations` / `chat_messages` | `id`, metadata, sanitized content, timestamp |
| `agent_tasks` | `id`, `type`, `state`, `start_at`, `end_at`, `cancel_requested`, `result_json`, `error` |
| `agent_events` | `task_id`, `sequence`, `event_type`, `payload_json`, `timestamp` |
| `agent_logs` | `id`, `task_id`, `action`, `status`, `source_ref`, `redacted_metadata`, `timestamp` |
| `research_sources` | `id`, `url`, `retrieved_at`, `content_hash`, `source_type`, `verification_state` |

## Deduplication

- Contact identity: normalized professional email + company where necessary; allow same person with changes while preserving history.
- Jobs: `(company_id, external_id)` if available; otherwise canonical URL, company+role and location heuristics with user confirmation for ambiguous matches.
- Email sends: unique `idempotency_key`; unique provider message ID when available; per-revision approval lock; indeterminate sends remain `uncertain` until reconciled.
- Applications: explicit duplication warnings; different roles at same company may be legitimate.

## Migrations and backups

Version all schema changes with Alembic and preserve existing data on upgrade. Test upgrades from the previous schema and export/restore. Store document bytes and metadata in one database transaction. Restrict local permissions to the current user and redact sensitive backup contents from logs.

## Data lifecycle

User controls delete/export. Set configurable retention for message bodies, AI conversation history and research cache. Revoking an email account clears provider session/credential reference without deleting user-owned application history by default.

## Revision 0003

`candidate_onboarding` stores the singleton stage, optional source resume ID, extraction status, draft profile JSON, source facts, field states and optimistic revision. A deleted source resume clears the foreign key. Confirmation removes the duplicate draft payload and retains the source facts and confirmed field states. Deleting the profile also clears this record. Downgrading to `0002` removes onboarding progress and provenance while preserving profile, resume and system data.

## Revision 0004

`conversations` stores titles and timestamps. `agent_tasks` stores the equivalent of paired chat messages alongside execution state, model, timestamps, consent-selected context categories and sanitized read actions. A foreign key cascades when a conversation is deleted. Diagnostic and extraction tasks contain no prompt text in the task table. Settings store career assistant consent and preferences. Downgrade removes Phase 3 tables while preserving earlier workspace data.

## Revision 0005

`discovery_records` stores typed company, job, contact and opportunity facts, user overrides and saved status. `discovery_keys` holds unique aliases. `research_sources` holds company links and bounded normalized cache snapshots. `research_evidence` holds field-level claims and source fingerprints. `discovery_tasks` stores progress, result IDs and sanitized failures. Downgrade removes Phase 4 records and preserves previous workspace tables.
