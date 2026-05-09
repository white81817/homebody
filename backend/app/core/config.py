"""
Application configuration – reads from environment variables / .env file.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Optional

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # ── Database ───────────────────────────────────────────────────────────────
    DATABASE_URL: str = (
        "postgresql+asyncpg://homebody:homebody@localhost:5432/homebody"
    )
    # Sync variant used by Alembic / Celery workers
    SYNC_DATABASE_URL: str = (
        "postgresql+psycopg2://homebody:homebody@localhost:5432/homebody"
    )

    # ── Redis / Celery ─────────────────────────────────────────────────────────
    REDIS_URL: str = "redis://localhost:6379/0"

    # ── JWT / Security ─────────────────────────────────────────────────────────
    SECRET_KEY: str = "change-me-in-production-use-a-long-random-string"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30

    # ── S3 / MinIO ─────────────────────────────────────────────────────────────
    S3_ENDPOINT_URL: str = "http://localhost:9000"
    S3_ACCESS_KEY: str = "minioadmin"
    S3_SECRET_KEY: str = "minioadmin"
    S3_BUCKET: str = "homebody"
    # Public base URL for constructing permanent asset URLs (optional)
    S3_PUBLIC_URL: Optional[str] = None

    # ── Frontend ───────────────────────────────────────────────────────────────
    FRONTEND_URL: str = "http://localhost:5173"

    # ── Blender (tier-2 render) ────────────────────────────────────────────────
    BLENDER_PATH: Optional[str] = None

    # ── Derived helpers ────────────────────────────────────────────────────────
    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def _ensure_async_driver(cls, v: str) -> str:
        """Ensure the DATABASE_URL uses the asyncpg driver."""
        if v.startswith("postgresql://"):
            return v.replace("postgresql://", "postgresql+asyncpg://", 1)
        if v.startswith("postgres://"):
            return v.replace("postgres://", "postgresql+asyncpg://", 1)
        return v

    def get_public_url(self, key: str) -> str:
        """Build a public (non-signed) URL for an S3 object."""
        base = (self.S3_PUBLIC_URL or self.S3_ENDPOINT_URL).rstrip("/")
        return f"{base}/{self.S3_BUCKET}/{key}"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached application settings singleton."""
    return Settings()
