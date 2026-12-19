"""Runtime configuration (environment variables; see backend/.env.example)."""

from __future__ import annotations

import sys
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

    # --- security (docs/SECURITY.md) ------------------------------------------
    app_env: Literal["development", "production"] = "development"
    """production: requires HOMEBODY_SIGNING_KEY, hides /api/docs, gates Blender on BLENDER_SANDBOX."""
    homebody_signing_key: SecretStr | None = None
    """≥ 32 random bytes (any string). Signs short-lived download URLs and keys the audit-log hashes.
    Unset in development → a random per-process key (links die on restart)."""
    homebody_data_key: SecretStr | None = None
    """Optional base64 32-byte key: stored files are envelope-encrypted (AES-256-GCM)."""
    homebody_data_key_previous: SecretStr | None = None
    """Previous data key, still accepted for decryption during rotation."""
    signed_url_ttl_s: int = Field(default=300, ge=10, le=3600)
    hsts_max_age: int = 31_536_000
    upload_rate_per_hour_per_ip: int = 120
    upload_rate_per_hour_per_project: int = 60
    ai_rate_per_hour_per_ip: int = 30
    ai_rate_per_hour_per_project: int = 20
    ai_rate_per_hour_per_account: int = 60
    daily_signup_grants: int = 500
    """Signup credits are granted to at most this many new accounts per UTC day (all IPs)."""
    account_retention_days: int = 365
    """Projects owned by an account are deleted after this many days without access."""
    retention_sweep_hours: float = 24.0
    """In-process retention sweep interval; 0 disables it (run `python -m app.maintenance purge`)."""
    audit_retention_days: int = 400
    privacy_notice_file: Path = REPO_DIR / "docs" / "PRIVACY_zh-TW.md"

    # --- vision provider ---------------------------------------------------
    photo3d_enabled: bool = True
    photo3d_provider: Literal["auto", "mock", "fal", "disabled"] = "auto"
    fal_key: SecretStr | None = None
    fal_3d_model: str = "fal-ai/trellis"
    fal_bg_model: str = "fal-ai/birefnet/v2"
    fal_queue_base_url: str = "https://queue.fal.run"
    photo3d_timeout_s: float = 300.0
    daily_photo3d_limit: int = 10
    project_photo3d_limit: int = 20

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
    daily_autolayout_limit: int = 100
    daily_planner_limit: int = 40
    planner_provider: Literal["auto", "mock", "openai"] = "auto"

    # --- uploads / projects ------------------------------------------------
    max_upload_bytes: int = 15 * 1024 * 1024
    max_image_pixels: int = 40_000_000
    max_image_edge: int = 2048
    max_plan_bytes: int = 5 * 1024 * 1024
    create_projects_per_hour_per_ip: int = 30
    access_code: SecretStr | None = None
    """If set, project creation requires header ``X-Access-Code`` (invite-only pilot)."""
    retention_days: int = 30

    # --- photo/video → 3D reconstruction and floor plan → 3D model ----------
    reconstruction_enabled: bool = True
    """Kill switch for every astra/reconstruction job (manual editing keeps working)."""
    reconstruction_provider: Literal["auto", "mock", "openai_astra"] = "auto"
    """auto = openai_astra when OPENAI_API_KEY is set, else mock."""
    astra_model: str = "gpt-6.3-astra"
    astra_max_output_tokens: int = 64_000
    reconstruction_timeout_s: float = 600.0
    max_concurrent_reconstructions: int = 1
    project_reconstruction_limit: int = 10
    """Provider calls per project (lifetime), shared by photo/video and floor plan → 3D jobs."""
    daily_reconstruction_limit: int = 50
    recon_max_upload_bytes: int = 100 * 1024 * 1024
    recon_max_images: int = 12
    recon_max_video_seconds: float = 60.0
    recon_video_frames: int = 12
    recon_frame_edge: int = 1536
    ffmpeg_bin: str = "ffmpeg"
    ffprobe_bin: str = "ffprobe"
    blender_bin: Path | None = None
    """When set, model-generated Blender scripts are executed (sandboxed subprocess) to build GLB/.blend."""
    blender_sandbox: Literal["container", "microvm", "sandbox-exec"] | None = None
    """How BLENDER_BIN is isolated. In production Blender only runs when this is set (an operator
    attestation that BLENDER_BIN is a wrapper running Blender in a no-network, no-secrets box)."""
    linux_sandbox: Literal["required", "auto", "off"] = "auto"
    """Linux: run Blender/ffmpeg/ffprobe in fresh user+PID+mount+net namespaces (bwrap or unshare).
    required = refuse when unavailable; auto = refuse in production, warn loudly in dev;
    off = never wrap (only when the tools already run in their own sandbox)."""
    blender_timeout_s: float = 180.0
    blender_deny_network: bool = True
    """macOS: wrap Blender in sandbox-exec with a deny-network profile."""
    max_asset_bytes: int = 50 * 1024 * 1024
    model_crosscheck_tolerance_pct: float = 5.0
    model_crosscheck_tolerance_mm: int = 150

    # --- accounts, credits and payments -------------------------------------
    billing_enabled: bool = False
    """Off: AI endpoints are free (pilot). On: they require X-Account-Token and spend credits."""
    signup_credits: int = 60
    create_accounts_per_hour_per_ip: int = 10
    entitlements_file: Path | None = None
    """Optional JSON overriding plan entitlements / feature costs (see app/billing/plans.py)."""
    payment_provider: Literal["payuni", "ecpay", "stripe"] = "payuni"
    public_base_url: str = "http://localhost:8000"
    payuni_env: Literal["sandbox", "production"] = "sandbox"
    payuni_mer_id: str | None = None
    payuni_hash_key: SecretStr | None = None
    payuni_hash_iv: SecretStr | None = None
    ecpay_env: Literal["sandbox", "production"] = "sandbox"
    ecpay_merchant_id: str | None = None
    ecpay_hash_key: SecretStr | None = None
    ecpay_hash_iv: SecretStr | None = None
    stripe_secret_key: SecretStr | None = None
    stripe_webhook_secret: SecretStr | None = None

    @property
    def db_path(self) -> Path:
        return self.data_dir / "homebody.sqlite3"

    @property
    def production(self) -> bool:
        return self.app_env == "production"

    @property
    def blender_allowed(self) -> bool:
        """Model-generated Blender code runs only in dev, or in production behind a declared sandbox."""
        if self.blender_bin is None:
            return False
        if self.blender_sandbox == "sandbox-exec":
            return (
                sys.platform == "darwin"
                and self.blender_deny_network
                and Path("/usr/bin/sandbox-exec").is_file()
            )
        return not self.production or self.blender_sandbox in ("container", "microvm")

    def production_problems(self) -> list[str]:
        """Hard misconfigurations that must stop a production start."""
        problems = []
        if self.production:
            key = self.homebody_signing_key.get_secret_value() if self.homebody_signing_key else ""
            if len(key) < 32:
                problems.append("HOMEBODY_SIGNING_KEY must be set (≥ 32 characters) in production")
            if not self.public_base_url.startswith("https://"):
                problems.append("PUBLIC_BASE_URL must be https in production")
            if self.mock_fallback_sample:
                problems.append("MOCK_FALLBACK_SAMPLE must be false in production")
        if self.linux_sandbox == "required":
            from .security import linux_sandbox

            if linux_sandbox.is_linux() and linux_sandbox.available_backend() is None:
                problems.append("LINUX_SANDBOX=required but neither bwrap nor unshare can create namespaces")
        return problems
