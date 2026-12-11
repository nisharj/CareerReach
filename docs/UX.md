# UX Specification — Professional Local Career Workspace

## Visual direction

Quiet, professional, useful. Inspired by restrained software dashboards (placementOps as installation/workspace reference). No decorative AI gradients/glow, no inflated match probabilities, no misleading success colors. Clear data table density and accessible contrast.

## Navigation

Left sidebar: Overview, AI Assistant, Discover, Companies, Contacts, Outreach, Inbox, Applications, Resumes, Skill Insights, Reminders, Activity, Profile, Settings. Support global search and keyboard command palette.

## Page behavior

| Page | Core controls and states |
| --- | --- |
| First run | Import PDF/DOCX or manual profile, correct extracted facts; AGY sign-in/status, consent |
| Dashboard | KPIs for saved/recent jobs, drafts awaiting approval, replies, deadlines; daily briefing; last refreshed timestamps |
| AI Assistant | Multi-turn text, file attachment, citation/source list, task progress, cancel, errors, review/approve transition |
| Discover | Filters: location, role, stack, experience, company size/industry; sourced results and evidence; add/compare |
| Companies/Contacts | Provenance badges, official careers page, contact verification status, outreach history, search/sort |
| Job detail | Eligibility gate, explainable match score, source text, missing skills, best resume, suggested follow-up |
| Outreach | Manual emails/CSV, intent, tone, individualized draft previews, edit/regenerate, quality, validation, explicit send confirmation |
| Inbox | Thread list, classification with manual correction, per-thread application link, opt-out flags |
| Applications | Kanban and dense table, statuses with transition history, deadlines, notes, attachments and follow-up prompts |
| Resumes | Multiple files, hashes, preview, category, default, choose for application |
| Insights | Missing skill frequency with cited job sample; differentiate evidence missing vs actual skill missing |
| Reminders | Due calendar/list, snooze/dismiss, opt-in notification schedule and recovery |
| Activity | Filterable timeline showing execution steps, sources, consent, errors, retries; no secrets |
| Settings | AGY executable/status; email account; startup/tray; backup/restore; data retention; privacy |

## Required UI states

Every async view: first-use empty state, loading progress, success, no-results, rate-limited, source unavailable, user action required, error with retry and cancelled. Distinguish source verified/uncertain/unknown. Show actual send receipt status, not 'sent' on click.

## Email confirmation design

A dedicated confirmation view renders: account, recipient address, subject, full body, attachment filename + hash, organization, duplicate/suppression warnings and final button 'Approve and send 1 email'. Multi-message campaigns require per-message preview/approval (batch UI may show each immutable item for explicit selection). Never precheck approval boxes.

## Accessibility/responsiveness

Keyboard focus, semantic tables and labels, screen reader status, readable contrast, responsive at 1366x768 and laptop widths. Prefer actual design validation and screenshots over generic placeholder cards.
