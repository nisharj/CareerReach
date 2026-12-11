# Windows Installation and Release Plan

**Target user experience:** one inspectable PowerShell installer to obtain a GitHub Release, plus `careerreach` executable/CLI and desktop shortcut opening localhost dashboard. **Not implemented yet.**

## Release artifact goals

- `careerreach-windows-x64.zip` or `careerreach-windows-x64.exe` as determined by PyInstaller spike.
- `checksums.txt`, release notes, version metadata, signed package where feasible.
- `install.ps1`, `uninstall.ps1` and controlled `update` logic, all versioned and reviewable.

## Install sequence

1. Check Windows architecture, current user write access and existing install.
2. Get explicit consent for scheduled startup/background service.
3. Download pinned/versioned published artifact from project GitHub Releases through HTTPS.
4. Validate SHA-256 and optional signature before executing.
5. Stop old service safely, preserve user workspace, install to `%LOCALAPPDATA%\CareerReach`.
6. Detect existing `agy` on PATH/config; don't overwrite or reinstall it; explain unavailable/auth status.
7. Prepare private user directory `%USERPROFILE%\CareerReach` and run non-destructive DB migrations.
8. Install optional tray/startup task and desktop/Start menu shortcuts.
9. Start on loopback, verify `/api/v1/health` and report actual URL; open browser.
10. If update fails, roll back binaries and keep data intact.

## Planned commands

- `careerreach` / `careerreach web`: open/run dashboard.
- `careerreach doctor`: check AGY path/auth contract, data dir, SQLite, browser runtime and email adapter.
- `careerreach status|start|stop|restart|url|version`.
- `careerreach backup|restore|update|uninstall`: user-confirmed for destructive actions.

The source checkout supports `careerreach`, `web`, `doctor`, `status`, `url`, and `version`. The rest of this command list and the end-user installer are release targets. See the [source setup](../README.md#run-from-source-on-windows).

## Build pipeline

1. React `npm ci && npm run build`.
2. Backend `python -m pytest` and static checks (run from project-managed `.venv`, since `alembic`, `pyinstaller`, `playwright`, and `ruff` are not assumed globally installed).
3. Copy frontend `dist/` into backend package resources.
4. Bundle Python runtime with PyInstaller `--onedir` (verified in Phase 0 CR-008 spike: FastAPI + Uvicorn + static SPA built in 60.8s at 29.5 MB and served `/api/v1/health` and `/` via `sys._MEIPASS` on `127.0.0.1`), Windows target runner.
5. Prefer Playwright `channel="msedge"` (preinstalled on Windows; verified in Phase 0 spike) with fallback to `channel="chrome"` or explicit user-triggered `playwright install chromium`, avoiding fragile bundled-Chromium revision mismatches.
6. Ensure imports/native modules, tray and browser runtime operate on clean Windows.
7. Run application startup/AGY absent/missing auth/browser unavailable tests.
8. Archive checksums; publish tagged GitHub release only after test confirmation.

## Clean-machine acceptance

No Python/Node/Go installation required for end user; AGY installed separately and discoverable; offline profile/DB UI works without online research; installer repeat and uninstall preserve or explicitly ask about user data; `doctor` returns actionable diagnostics and the dashboard launches without dev servers.

## Caution

Never publish a fake `irm ... | iex` URL or tell users release exists before build artifacts are published. Where possible provide a downloadable script users can inspect before running it.
