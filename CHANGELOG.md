# Changelog

## Unreleased

- Added the persistent candidate profile and PDF/DOCX resume library with deterministic previews and approval-based profile updates.
- Strengthened local session bootstrap with a launcher-issued secret before allowing access to candidate data.

- Added the Phase 1 loopback dashboard, lifecycle and diagnostic APIs, local session protection, and CLI commands.
- Added the initial SQLite settings migration and locked Windows source setup.
- Added tests for authorization, persistence, restart and duplicate launch behavior, plus dashboard and Edge coverage.

## Resume-first Phase 2 enhancement

- Added resumable onboarding, local evidence-backed draft extraction, explicit confirmation, and a dashboard profile summary.
- Expanded subsequent resume comparisons with revision-bound approval of new, changed and conflicting facts.

## Phase 3 assistant

- Added guarded AGY diagnostics and execution, persistent conversations, authenticated task streaming, cancellation and action history.
- Added explicit online-processing consent and bounded career context, with permission-checked resume extraction and local fallback.
- Added a dashboard route to defer setup and resume the saved onboarding stage later.

## Phase 4 discovery

- Added public board and seeded page research, saved leads, field evidence, and durable task progress.
- Hardened the pinned HTTP transport and revoked earlier AGY approval at the start of each new guard verification.
