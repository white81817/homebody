"""Runtime configuration (environment variables; see backend/.env.example)."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore", case_sensitive=False)

    data_dir: Path = BACKEND_DIR / "data"
    frontend_dist: Path = REPO_DIR / "frontend" / "dist"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])

    # --- vision provider ---------------------------------------------------
    vision_provider: Literal["auto", "mock", "anthropic", "openai", "gemini"] = "auto"
    """auto = first provider with an API key, else mock."""
    vision_model: str | None = None
    """Overrides the provider-specific model below."""
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = "claude-opus-5-5"
    anthropic_base_url: str = "https://api.anthropic.com"
    openai_api_key: SecretStr | None = None
    openai_model: str | None = None
    openai_base_url: str = "https://api.openai.com"
    gemini_api_key: SecretStr | None = None
    gemini_model: str | None = None
    gemini_base_url: str = "https://generativelanguage.googleapis.com"
    vision_max_output_tokens: int = 16_000

    mock_fixtures_dir: Path = BACKEND_DIR / "fixtures"
    mock_delay_ms: int = 0
    mock_fallback_sample: bool = False
    """Dev only: unknown images get the sample extraction instead of an error."""

    # --- spend / concurrency guard ------------------------------------------
    extraction_enabled: bool = True
    max_concurrent_extractions: int = 2
    queue_wait_s: float = 10.0
    extraction_timeout_s: float = 90.0
    min_repair_budget_s: float = 15.0
    project_extraction_limit: int = 5
    daily_extraction_limit: int = 200

    # --- uploads / projects ------------------------------------------------
    max_upload_bytes: int = 15 * 1024 * 1024
    max_image_pixels: int = 40_000_000
    max_image_edge: int = 2048
    max_plan_bytes: int = 5 * 1024 * 1024
    create_projects_per_hour_per_ip: int = 30
    access_code: SecretStr | None = None
    """If set, project creation requires header ``X-Access-Code`` (invite-only pilot)."""
    retention_days: int = 30

    @property
    def db_path(self) -> Path:
        return self.data_dir / "homebody.sqlite3"
