import logging
import re
import sqlite3
import subprocess
import webbrowser

import typer
from pydantic import ValidationError

from backend.config import Settings, load_settings
from backend.runtime import app_version
from desktop.server import Instance, LaunchError, active_instance, start_or_connect
from scripts.phase0_agy_poc import AgyContractError, discover_agy, probe_version

app = typer.Typer(add_completion=False, help="Open and inspect the CareerReach local dashboard.")


def settings_or_exit() -> Settings:
    try:
        return load_settings()
    except ValidationError:
        typer.echo("Invalid configuration. Check the CAREERREACH_* environment settings.", err=True)
        raise typer.Exit(2) from None


def launch(open_browser: bool) -> None:
    settings = settings_or_exit()

    def on_ready(instance: Instance) -> None:
        typer.echo(instance.url)
        if open_browser:
            try:
                if webbrowser.open(instance.access_url):
                    return
            except (OSError, webbrowser.Error):
                pass
            typer.echo("Use careerreach url --access to open an authenticated dashboard.", err=True)

    try:
        start_or_connect(settings, on_ready)
    except LaunchError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from None
    except (OSError, SystemExit):
        typer.echo("CareerReach could not start. Check permissions and local configuration.", err=True)
        raise typer.Exit(1) from None


@app.callback(invoke_without_command=True)
def default(context: typer.Context) -> None:
    if context.invoked_subcommand is None:
        launch(open_browser=True)


@app.command()
def web(
    no_browser: bool = typer.Option(False, help="Print the dashboard URL without opening a browser."),
) -> None:
    """Start or connect to the loopback server."""
    launch(open_browser=not no_browser)


@app.command()
def doctor() -> None:
    """Inspect local prerequisites and the installed AGY version."""
    settings = settings_or_exit()
    typer.echo(f"CareerReach {app_version()}")
    typer.echo(f"SQLite {sqlite3.sqlite_version}")
    build = "available" if (settings.frontend_dir / "index.html").is_file() else "missing"
    typer.echo(f"Dashboard build: {build}")
    typer.echo("Server: running" if active_instance(settings) else "Server: stopped")
    binary = discover_agy(settings.agy_path)
    if binary is None:
        typer.echo("AGY: unavailable. Install AGY or set CAREERREACH_AGY_PATH.")
        return
    try:
        detected = probe_version(binary)
    except (OSError, subprocess.TimeoutExpired, AgyContractError):
        typer.echo("AGY: installed, version check failed.")
        return
    if re.fullmatch(r"\d+\.\d+\.\d+", detected):
        typer.echo(f"AGY: {detected}")
    else:
        typer.echo("AGY: unknown version format")


@app.command()
def version() -> None:
    """Print the installed CareerReach version."""
    typer.echo(app_version())


@app.command()
def status() -> None:
    """Report whether a verified local server is ready."""
    instance = active_instance(settings_or_exit())
    if instance:
        typer.echo(f"Running at {instance.url}")
    else:
        typer.echo("Stopped")


@app.command()
def url(access: bool = typer.Option(False, help="Print a private browser access link.")) -> None:
    """Print the verified running dashboard URL."""
    instance = active_instance(settings_or_exit())
    if instance is None:
        typer.echo("CareerReach is not running. Start it with careerreach web.", err=True)
        raise typer.Exit(1)
    typer.echo(instance.access_url if access else instance.url)


def main() -> None:
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    app()


if __name__ == "__main__":
    main()
