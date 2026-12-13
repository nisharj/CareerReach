# Product Requirements Document (PRD)

**Status:** Finalized functional scope; implementation pending. Owner: CareerReach team. Target: Windows-first local app. Reference: placementOps installation model, not its language.

## Product goal

Personal AI-assisted job outreach workspace using existing AGY CLI, resumes/skills and local browser UI. Help discover relevant companies and jobs, find legitimate professional contacts, draft thoughtful individually tailored outreach with user approval, manage applications and provide timely reminders.

## Personas and primary journeys

- **Candidate:** Maintain one career profile and several specialized resumes; find relevant vacancies/companies/contacts; ask agent to draft or analyze; explicitly approve selected emails; track outcomes.
- **Maintainer/agent:** Implement isolated modules with testable business rules and auditable actions.

Core journeys:
1. First-run setup → enter/upload profile → correct extracted facts → save locally.
2. Discover jobs/startups → inspect sources/recency → save company/job → select relevant resume.
3. Paste job URL/description → extract requirements and eligibility → get explainable match + missing skills → suggested actions.
4. Discover public hiring contacts → verify provenance → add verified contacts to outreach, or use company careers page if no reliable email exists.
5. Paste one/many professional email addresses → purpose/instructions → personalized drafts → quality and duplicate checks → review exact recipient/body/resume → **approve** → send → receipt/status → reminder suggestion.
6. Receive/sync replies → classify with user-reviewable accuracy → update application statuses → schedule/revoke follow-ups.
7. Open app → daily briefing → review new vacancies, replies, deadlines, overdue reminders, skills recommendations and action log.

## Scope and acceptance criteria

| ID | Module | Required functionality | Verifiable acceptance criterion |
| --- | --- | --- | --- |
| FR-01 | Profile | Name/contact/education/skills/projects/experience/certifications/links/roles/locations/availability, correctable resume parsing | Saved details survive restart and user can edit incorrect extraction |
| FR-02 | Resumes | Multiple PDF/DOCX versions, categories, previews, upload security, non-destructive originals | Choose among Java/Python/full-stack/AI resumes; file hash and metadata persist |
| FR-03 | AI assistant | Natural language intent, history, AGY adapter, tool progress, cancel, attachments, source visibility | Task results valid and user can cancel; no CLI command assumptions |
| FR-04 | Job discovery | Public job sources, filters, source URLs, freshness, deduplication | Every shown job includes source and last-verified timestamp |
| FR-05 | Startup discovery | Location/industry/technology/hiring signals; saved companies | Search results separate active hiring evidence from company-fit speculation |
| FR-06 | Hidden opportunities | Relevant companies without postings, honest classification | Never mark unadvertised company as confirmed hiring |
| FR-07 | Contacts | HR/recruiter/founder/team-lead public professional contacts + source + verification status | No guessed email presented as verified; unavailable is permitted |
| FR-08 | Job URL analyzer | Parse role, experience, eligibility, skills, deadline, apply link, contacts if publicly available | Unreachable URL prompts paste; missing fields marked unknown |
| FR-09 | Match analyzer | Explainable weighted compatibility; hard eligibility gates | Mandatory unmet criterion flagged regardless of score; rationale visible |
| FR-10 | Resume selection | Rank versions for a job, user override | Selected resume attachment must match final preview |
| FR-11 | Manual outreach | Manual list/CSV/saved contacts, instructions, individualized drafts, sender account, review | Multiple recipients are individual messages, not accidental CC; preview first |
| FR-12 | Email quality | Grammar, tone, length, personalization, relevance, unsupported claims, attachment integrity | Warnings shown and user can edit/regenerate before approval |
| FR-13 | Inbox | Career-related replies, categories, thread linking, opt-out handling | Sync cannot send messages; stop follow-up for opt-out |
| FR-14 | Application tracking | Status, notes, jobs/contacts/resumes, timelines, board/table | All status transitions tracked with timestamps |
| FR-15 | Duplicate prevention | Company+role+job URL, email/contact/thread duplicate detection | Warns before application/email and blocks ambiguous retries |
| FR-16 | Skill gaps | Aggregate verified requirements across jobs, skill frequency, priorities | Distinguish skill absent from profile vs confirmed missing capability |
| FR-17 | Briefing | New jobs, deadlines, pending replies/follow-ups, suggested actions | Shows evidence-backed actionable summary without phantom updates |
| FR-18 | Reminders | Manual/AI-suggested, calendar, Windows notifications, restart recovery | Fires while tray background service running; missed reminders recovered |
| FR-19 | Action history | Tool calls, results, sources, approvals, retries, errors, timestamps | Shows why/what, masks secrets; supports searchable task history |

## Priorities

- **P0:** FR-01/02/03 basics, job description analysis, draft workflow, explicit approval, email-safe state machine, SQLite, audit logs, runtime packaging spike.
- **P1:** discovery, contact provenance, job matching, application tracker, inbox, duplicates, scheduler.
- **P2:** startup/hidden opportunity research, skill analytics, richer daily briefing, optional email provider expansion.

All 19 modules are in the final product scope; priorities determine delivery order, **not** omission.

## Key business rules

- Outgoing communications require positive human approval for exact message content and attachment. No autonomous send/follow-up.
- Research is not contact verification; `inferred_unverified` addresses never auto-send.
- Match score is not official ATS score or acceptance probability. Hard gates remain separate.
- Follow-ups should be suggested (default after five days) and never sent automatically.
- Suppression/opt-out lists override ordinary outreach operations.
- Windows background tasks work only while machine is running; recover missed scheduled reminders on restart.
- Default maximum daily sends: 10, configurable conservatively; provider quotas/terms take precedence.

## Non-functional requirements

- **Privacy:** local persistent data, minimal external transfers, secrets in OS-protected storage.
- **Reliability:** no duplicate email on uncertain provider status; restart-safe scheduler/task recovery; backups.
- **UX:** keyboard-accessible, responsive dashboard, clear progress/error/verification statuses; professional restrained aesthetic.
- **Performance target:** dashboard usable after launch on typical Windows laptop; streaming progress for >2-second tasks; long research async to UI; formal benchmark later.
- **Maintainability:** Python/JS modular services, typed backend schemas, provider interfaces, migrations, automated tests.
- **Offline limitations:** database, profile and drafts may work offline; research, sending and possibly AGY need network.

## Explicit non-goals for v1

- Automated bulk unsolicited marketing, covert scraping, bypassing website controls.
- Automatic job applications on third-party sites, paid subscriptions or cloud synchronization.
- AI-fabricated resume accomplishments or arbitrary shell control.

## Open technical decisions (feasibility gates)

1. AGY CLI exact invocation, model authentication, streaming, concurrency and usage limits must be measured on user machine.
2. Gmail/Outlook integration: prefer official provider OAuth APIs; evaluate browser-assisted fallback compliance and failure recovery.
3. PyInstaller packaging: test embedded frontend, notification/tray and Playwright browser runtime on clean Windows.
4. Research availability and contact verification limits from public sources.

See [ROADMAP](IMPLEMENTATION_PLAN.md) for gates; do not assume completion.

## Phase 2 resume-first onboarding

New users start with an upload or manual entry, local analysis, missing-information questions, and an editable review. Saving progress retains the draft. Confirmation creates the profile and selects the initial resume as default. Returning users with an existing profile see the dashboard directly. Later uploads propose new, changed or conflicting facts for explicit approval. Missing experience and salary expectations are optional.

## Phase 3 implementation scope

The assistant supports career guidance, profile and resume analysis, role suggestions and professional writing with user-selected context. App-managed reads are limited to permitted candidate and resume fields. Online assistant processing is opt-in. Resume onboarding requests separate consent before sending the selected document text and always offers local extraction. External discovery and sending remain outside Phase 3.

## Phase 4

Research covers selected registered sources. Published postings and professional contacts carry evidence. Hiring signals and expansion leads are labeled separately from confirmed vacancies. Users can save or correct records while preserving attributable source claims.
