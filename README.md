# CareerReach AI

**Status:** The Windows source checkout includes the candidate profile and resume workspace. See [project status](docs/PROJECT_STATUS.md) for verification and review gates.

CareerReach is a **Windows-first, local-first AI career assistant**. It opens a browser dashboard from an installed CLI/EXE, works with the user's **already-installed Antigravity (`agy`) CLI**, stores private information locally, and supports job/startup discovery, public hiring-contact research, eligibility and resume analysis, approval-based email outreach, application tracking, skill insights and reminders.

**Repository:** https://github.com/nisharj/CareerReach

## Start here

| Audience | Read these documents in order |
| --- | --- |
| New team member | [Requirements](docs/REQUIREMENTS.md) → [Architecture](docs/ARCHITECTURE.md) → [Roadmap](docs/IMPLEMENTATION_PLAN.md) → [Team workflow](docs/TEAM_WORKFLOW.md) |
| AI coding agent | [AGENTS.md](AGENTS.md) → [Tasks](docs/IMPLEMENTATION_PLAN.md) → [Testing](docs/TESTING.md) |
| Backend developer | [Architecture](docs/ARCHITECTURE.md) → [API](docs/API.md) → [Database](docs/DATABASE.md) → [Security](docs/SECURITY.md) |
| Frontend developer | [UX](docs/UX.md) → [API](docs/API.md) → [Requirements](docs/REQUIREMENTS.md) |
| Release engineer | [Distribution](docs/DISTRIBUTION.md) → [Testing](docs/TESTING.md) |

## Scope summary

1. Profile and resume management (multiple Java/Python/full-stack/AI resumes)
2. Conversational AI assistant via existing `agy` CLI
3. Job, company, startup and potential/unadvertised-opportunity research
4. Public professional hiring contact discovery with evidence, validation and provenance
5. Job URL/description analysis; eligibility, explainable compatibility and skill gap assessment
6. Smart resume selection without fabricating qualifications
7. Manual recipient lists, personalized drafting, quality checking and **explicit per-message approval** before email sending
8. Career inbox/reply tracking; application status tracking and duplicate prevention
9. Daily briefing; follow-up and deadline reminders; Windows notifications
10. Transparent AI execution logs and safe, cancellable tasks

Read [the complete requirements](docs/REQUIREMENTS.md) for acceptance criteria.

## Final technology choices

- **UI:** React + Vite + JavaScript, Tailwind CSS, shadcn/ui, React Router, Zustand, TanStack Query
- **Backend:** Python + FastAPI, Pydantic, SQLAlchemy, Alembic, SQLite
- **AI:** installed AGY CLI through a Python adapter, validated structured responses, controlled agent tools
- **Automation:** Playwright where allowed, preferably official provider OAuth APIs for email integration; explicit send approvals
- **Background:** APScheduler, Windows tray/notification support
- **Distribution:** PyInstaller + signed/checksummed GitHub Releases + reviewable PowerShell install script
- **Out of scope for v1:** Go, Docker, cloud deployment, Supabase, LangGraph/LangChain, paid APIs, bulk unsolicited email campaigns

## Run from source on Windows

Install Python 3.11 or let uv provision it, install uv, and use Node.js 20.19+ or 22.12+ with npm. Microsoft Edge is required for the browser test. From the repository root:

```powershell
.\scripts\setup-dev.ps1
uv run --locked --no-sync careerreach doctor
uv run --locked --no-sync careerreach
```

The first launcher owns the foreground server. Keep that terminal open and use Ctrl+C to stop it. Another invocation connects to the running instance. Use `.\scripts\start-dev.ps1 -NoBrowser` to print the URL without a browser launch. From another terminal, run `uv run --locked --no-sync careerreach status`, replacing `status` with `url` or `version` as needed.

Open **Profile** to save or edit your candidate details. In **Resumes**, upload a PDF or DOCX, select it to preview extracted text, and approve individual suggestions before they change your profile. You can tag documents and select a default resume.

For a manual browser launch, run `uv run --locked --no-sync careerreach url --access` in a private terminal and open the access link. Plain `url` output identifies the server. An existing browser tab needs a fresh access link after a server restart.

The built dashboard and API share an origin. Local state defaults to `%LOCALAPPDATA%\CareerReach`, with SQLite in `%USERPROFILE%\CareerReach`. See [development scripts and verification](scripts/README.md).

A one-command PowerShell installer will **eventually** download and SHA-256-verify a published Windows release, install it per-user, detect existing `agy`, create optional background startup, initialize local storage, and open a localhost browser dashboard. The URL and installer command must not be published as working until verified by a clean-machine release test.

## Development process

Implement phases in order. **Phase 0 (AGY feasibility)** is a release-blocking spike: verify the actual installed AGY version and programmatic/streaming capabilities before committing to an invocation method. Create mocks for AI/provider integrations so frontend and backend development can proceed independently.

Track work using the [roadmap and dependency gates](docs/IMPLEMENTATION_PLAN.md). Branch per feature, add tests, create PRs, and follow [TEAM_WORKFLOW.md](docs/TEAM_WORKFLOW.md).

## Non-negotiables

- **Never send emails or application submissions without explicit human approval** tied to an immutable draft and attachment digest.
- **Never invent** hiring contacts, emails, job offers, company facts or credentials/experience.
- Surface evidence, confidence/verification labels, timestamps and limitations for external research.
- All research content, received email and AI responses are untrusted; enforce security in backend code.
- Store profiles, resumes, auth tokens and browser session files outside the repository. Do not commit real personal data.
- Avoid claiming implemented features work until tested; documentation is specification, not completion proof.

## Reference

[placementOps](https://github.com/RAN-GAN/placementOps) is a reference for a local-first CLI installer + embedded browser dashboard + AGY user experience. CareerReach is a separate Python/JavaScript application with a different feature set.

## First launch

CareerReach opens onboarding until a profile is saved. Upload a resume or continue manually, review the local extraction, answer the remaining questions you want to answer, and confirm the profile. Use **Save progress** to resume from a saved draft after closing the application. The initial resume becomes the default on confirmation. Later uploads offer reviewed updates from **Resumes**. Extraction works locally on supported text patterns. Scanned resumes and formats it does not recognize can be completed manually.

## AI assistant

Open **Settings**, review AGY status and run **Run guarded inference test**. The test sends a fixed synthetic prompt. A successful test unlocks inference for the current server process and executable fingerprint. Enable online processing and save settings, then open **AI Assistant**. Choose which candidate context to include for each turn. **Activity** shows actual task outcomes.

Resume onboarding offers local extraction or a separate online consent action for the selected resume. Failed AI extraction falls back locally. See [project status](docs/PROJECT_STATUS.md) for the current live acceptance gate.

## Career research

Add a company and register its public board, careers page, or feed under **Companies**. Choose the registered sources in **Jobs** to search openings. **Startups**, **Hiring Contacts**, and **Hidden Opportunities** share the same company and evidence records. [Source coverage and testing](docs/DISCOVERY.md)
