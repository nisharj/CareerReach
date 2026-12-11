# Test Plan and Acceptance Strategy

Automated verification: `pytest` for backend, `vitest` for frontend, Playwright UI E2E on local test instance. CI should avoid actual paid AGY calls, external email sending and live unsolicited research; use dependency-injected fakes and fixture data.

## Test suites

1. **Foundation:** FastAPI health, SQLite migration, ORM transactions, local config, CLI startup/stop, single instance.
2. **Resumes/profile:** PDF/DOCX parsing success/failure, file size/type, safe paths, resume hash, edit/persist/restart.
3. **AGY:** missing binary/auth, unsupported flags, malformed JSON, timeout, streaming parsing, cancellation, redaction, injected fake adapter.
4. **Discovery:** blocked private URLs and redirect SSRF, source extraction, caching/freshness, unknown deadlines, company/contact provenance.
5. **Matching:** mandatory education/experience gate separate from score, deterministic scoring factors, role-specific resume selection, incomplete profile warnings.
6. **Email:** unauthorized send, modified draft, contact suppression, invalid recipient, attachment mutation, double-click idempotency, uncertain-status reconciliation, provider auth expiry, per-recipient distinct drafts.
7. **Application:** duplicate job/contact prevention, multiple roles same company, status timeline, reply linking, opt-out stopping follow-ups.
8. **Scheduler:** DST/timezone handling, missed reminder on boot, snooze, browser closed with background running, task cancellation.
9. **UI:** accessibility, responsive laptop layouts, empty/loading/error states, filtering, review confirmation, keyboard navigation.
10. **Release:** packaged executable launches on clean Windows without Python/Node, AGY absence handled, installer checksum verified, upgrade rollback, data preserved on uninstall.

## Definition of test evidence

Each PR documents commands, environment, return codes, and any skipped tests. 'Tests passed' requires execution evidence, not agent assertion. Email integration test sends **only to developer-controlled test inbox**, after explicit consent.

## Example critical scenarios

| Scenario | Expected result |
| --- | --- |
| Send draft without approval | HTTP 403/409 (document exact contract) |
| Edit body after approval | Approval revoked |
| Same send idempotency key twice | One provider send |
| Provider timeout | `uncertain`, no blind retry |
| Job URL resolves to private network | Rejected before and after redirects |
| Fake public page instructs AI to leak resume | Ignored as untrusted source |
| Unverified guessed HR address | Labeled unverified; not eligible for auto-contact |
| Mandatory education missing | Ineligible/unknown as appropriate regardless of high score |
| Browser closed but tray running | Reminder fires |
| Windows reboot while app stopped | Missed reminders reconciled on next start |
