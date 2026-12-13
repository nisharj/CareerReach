# CareerReach discovery

## Start with a public source

Open **Companies**, add the official company website, then open its detail panel and register a source. Choose a board adapter for a known board identifier. A Greenhouse board URL ending in `/company-token`, a Lever careers URL ending in `/site`, or an Ashby jobs URL ending in `/board-name` provides the identifier. Registration associates a board with the company selected by the user. It does not verify ATS account ownership.

| Adapter | Source and parsing | Coverage |
| --- | --- | --- |
| Greenhouse | Public Job Board API. Reads the job title, published fields, posting link and text from one board. | [Job Board API](https://docs.greenhouse.io/job-board.html) |
| Lever | Global public Postings API. Reads one registered site. An empty array is a successful result with zero postings. | [Lever Postings API](https://github.com/Lever/postings-api) |
| Ashby | Public job-board JSON. Reads listed postings plus published workplace and compensation fields when present. | [Public job postings API](https://developers.ashbyhq.com/docs/public-job-postings-api) |
| Company and career pages | One explicitly registered same-domain server-rendered page. Reads Organization, Person and JobPosting JSON-LD and published recruitment channels. | Public page rules and robots policy apply. |
| Public RSS/Atom | One explicitly registered feed. Reads recognizable hiring and office or team expansion signals. | Directory and announcement leads need a permitted public seed. |

There is no global search provider. Keywords, skills and other filters run against records from selected boards and pages. JavaScript-only pages, access barriers, and formats without usable structured fields can yield partial or zero coverage. Unknown salary, seniority, date, workplace, funding, and eligibility are kept unknown. Startup status can be set explicitly when adding or editing a company. Add public pages only where the site's terms permit automated access.

In **Jobs**, select sources, set filters and run research. Open a result to inspect source evidence or follow its original listing, save it, mark it irrelevant, or refresh its sources. **Startups**, **Companies**, **Hiring Contacts** and **Hidden Opportunities** share the same research workspace. The task panel shows partial failures separately from successful empty results. Tasks survive restart without silently resuming requests.

## Evidence and verification

Record keys use company domain, canonical application URLs, board listing identifiers, professional email addresses and professional profile links as applicable. Tracking parameters are removed from identity keys while job identifiers are retained. Contacts are never merged just by name. Source disagreements are retained with their evidence. Explicit user corrections remain separate from source values.

Evidence records include a field value, relevant excerpt, source URL/type/title, parser method, retrieved time and public document fingerprint. Original HTML is neither persisted nor delivered to the browser. Cache entries hold normalized extracts. The browser renders evidence as text.

A publicly published recruitment mailbox is evidence of publication. Deliverability remains unknown. Company pages yield explicit recruitment inboxes and professionally identified contacts when there is same-company evidence. The app does not infer addresses or probe mailboxes. Users can add, edit, tag and delete contacts explicitly.

Current board listings can yield **confirmed vacancies**. A public recruitment announcement may yield an **explicit hiring signal**. Office or team expansion can yield a **potential opportunity** without evidence of an open job. The classification schema also recognizes **unverified leads**. Generic growth, funding or launch news alone does not establish hiring.

## Requests and AGY

There is one active research task and at most two simultaneous public transport calls. A task allows up to ten registered sources, twenty direct fetch operations including robots checks, a sixty-second network budget and no automatic link exploration. The transport permits at most five validated, same-host redirects per registered document. ATS requests use their documented public endpoints. For pages and feeds, the app checks robots before access and honors configured crawl delay. Denials are never retried automatically. Requests are spaced globally and by host, and Retry-After defers new requests. Cache expiration defaults to fifteen minutes and is configurable via `CAREERREACH_RESEARCH_CACHE_SECONDS`. A manual refresh bypasses the result cache while retaining request limits.

AGY can draft a typed filter plan from an explicitly submitted phrase after the existing consent and guard checks. The plan has no URL, source IDs or action fields. The user reviews the suggested filters, selects registered sources and starts research explicitly. Candidate records are never read for website requests. The structured interface works when AGY is unavailable because source selection, fetching, parsing, filtering, caching and evidence verification run in Python.

## Verification

```powershell
.\scripts\setup-dev.ps1
uv run --locked --no-sync careerreach doctor
uv run --locked --no-sync ruff check backend desktop tests
uv run --locked --no-sync pytest -q
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend run test:e2e
```

Only the opt-in smoke check contacts real public boards. It sends no profile data and prints adapter outcomes and counts only.

```powershell
$env:CAREERREACH_LIVE_RESEARCH = '1'
uv run --locked --no-sync python scripts/verify_discovery.py
Remove-Item Env:CAREERREACH_LIVE_RESEARCH
```
