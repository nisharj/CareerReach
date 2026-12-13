import os
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

SOURCE_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CAREERREACH_")

    state_dir: Path = Field(
        default_factory=lambda: (
            Path(os.getenv("LOCALAPPDATA") or Path.home() / ".local" / "state") / "CareerReach"
        ),
    )
    workspace_dir: Path = Field(default_factory=lambda: Path.home() / "CareerReach")
    frontend_dir: Path = SOURCE_ROOT / "frontend" / "dist"
    port: int = Field(default=8765, ge=1, le=65535)
    agy_path: str | None = None
    research_cache_seconds: int = Field(default=900, ge=0, le=3600)

    @field_validator("state_dir", "workspace_dir")
    @classmethod
    def outside_source_tree(cls, path: Path) -> Path:
        path = path.expanduser().resolve()
        if (SOURCE_ROOT / "pyproject.toml").is_file() and path.is_relative_to(SOURCE_ROOT):
            raise ValueError("Runtime data must be stored outside the source tree.")
        return path

    @property
    def database_path(self) -> Path:
        return self.workspace_dir / "careerreach.db"

    @property
    def instance_path(self) -> Path:
        return self.state_dir / "config.local.json"


def load_settings() -> Settings:
    return Settings()
