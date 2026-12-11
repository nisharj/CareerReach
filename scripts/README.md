# Development scripts

Run these commands from the repository root on Windows. Install uv and Node.js 20.19+ or 22.12+ first. uv uses Python 3.11 and a project-managed `.venv`.

```powershell
.\scripts\setup-dev.ps1
.\scripts\start-dev.ps1
```

The setup script installs locked Python and npm dependencies and builds the dashboard. Run `start-dev.ps1 -NoBrowser` to print the URL without opening the default browser. The first process serves in the foreground. Use Ctrl+C to stop it. Rebuild and restart after source changes.

| Setting | Default or behavior |
| --- | --- |
| `CAREERREACH_STATE_DIR` | `%LOCALAPPDATA%\CareerReach`, launcher state and instance lock |
| `CAREERREACH_WORKSPACE_DIR` | `%USERPROFILE%\CareerReach`, private SQLite database |
| `CAREERREACH_PORT` | `8765`, falls back to an available loopback port |
| `CAREERREACH_AGY_PATH` | Optional executable override for the CLI doctor |
| `CAREERREACH_FRONTEND_DIR` | Advanced override for the compiled frontend directory, defaults to `frontend/dist` |

## Verification

```powershell
uv run --locked --no-sync ruff check backend desktop tests/test_foundation.py
uv run --locked --no-sync pytest -q
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend run test:e2e
```

The browser test uses an isolated Edge session and a temporary workspace. Set `CAREERREACH_SCREENSHOT_DIR` to an existing output directory if you want the test to capture the overview and dark settings page.

## Phase 0 proof-of-concept scripts

- [phase0_agy_poc.py](phase0_agy_poc.py) contains the validated AGY subprocess contract and restrictions. The live test requires `CAREERREACH_LIVE_AGY=1` and an authenticated local executable.
- [phase0_email_poc.py](phase0_email_poc.py) contains the local approval and idempotency proof of concept exercised by the fake provider tests.
