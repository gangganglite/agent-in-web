from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="AIW_",
        env_file=Path(__file__).resolve().parents[1] / ".env",
        extra="ignore",
    )

    data_dir: Path = PROJECT_ROOT / "data"
    host: str = "127.0.0.1"
    port: int = 8600
    cookie_secure: bool = False
    frontend_dist: Path = PROJECT_ROOT / "frontend" / "dist"
    otel_enabled: bool = False
    otel_service_name: str = "aiw-console"
    otel_endpoint: str | None = None
    otel_sample_ratio: float = Field(default=1.0, ge=0.0, le=1.0)
    otel_arms_license_key: str | None = None
    otel_arms_project: str | None = None
    otel_cms_workspace: str | None = None


def ensure_data_dir(settings: Settings) -> None:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.data_dir.chmod(0o700)
    (settings.data_dir / "workspaces").mkdir(parents=True, exist_ok=True)
    (settings.data_dir / "tmp").mkdir(parents=True, exist_ok=True)
