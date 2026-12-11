# Development scripts

Run these commands from the repository root on Windows. Install uv and Node.js 20.19+ or 22.12+ first. uv uses Python 3.11 and a project-managed `.venv`.

```powershell
.\scripts\setup-dev.ps1
.\scripts\start-dev.ps1
```

The setup script installs locked Python and npm dependencies and builds the dashboard. Run `start-dev.ps1 -NoBrowser` to print the URL without opening the default browser. From a private terminal, run `uv run --locked --no-sync careerreach url --access` to obtain the browser access link for that server. The first process serves in the foreground. Use Ctrl+C to stop it. Rebuild and restart after source changes.

| Setting | Default or behavior |
| --- | --- |
| `CAREERREACH_STATE_DIR` | `%LOCALAPPDATA%\CareerReach`, launcher state and instance lock |
| `CAREERREACH_WORKSPACE_DIR` | `%USERPROFILE%\CareerReach`, private SQLite database |
| `CAREERREACH_PORT` | `8765`, falls back to an available loopback port |
| `CAREERREACH_AGY_PATH` | Optional executable override for the CLI doctor |
| `CAREERREACH_FRONTEND_DIR` | Advanced override for the compiled frontend directory, defaults to `frontend/dist` |

## Verification

```powershell
uv run --locked --no-sync ruff check backend desktop tests/test_foundation.py tests/test_workspace.py
uv run --locked --no-sync pytest -q
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend run test:e2e
```

The browser tests use isolated Edge sessions and temporary workspaces. Set `CAREERREACH_SCREENSHOT_DIR` to capture the profile and resume-review screens using synthetic candidate data.

## Phase 0 proof-of-concept scripts

- [phase0_agy_poc.py](phase0_agy_poc.py) contains the validated AGY subprocess contract and restrictions. The live test requires `CAREERREACH_LIVE_AGY=1` and an authenticated local executable.
- [phase0_email_poc.py](phase0_email_poc.py) contains the local approval and idempotency proof of concept exercised by the fake provider tests.
