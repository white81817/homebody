"""Request/response models for /api (exported to TypeScript with the plan schema)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import ConfigDict, Field, model_validator

from ..billing.plans import PlanEntitlements, Product
from ..catalog import CatalogItem
from ..photo3d.analyze import CustomFurnitureItem
from ..plan.schema import AssetKind, Crop, FurnitureInstance, Id, Model, PlanV1, PlanWarning, PxPoint
from ..plan.validate import Issue


class CreateProjectRequest(Model):
    name: Annotated[str, Field(min_length=1, max_length=100)] = "未命名專案"


class CreateProjectResponse(Model):
    id: str
    edit_token: str
    """Keep secret; send as header ``X-Edit-Token``. Not recoverable."""
    version: int


class ImageInfo(Model):
    id: str
    width: int
    height: int
    sha256: str


class ProjectResponse(Model):
    id: str
    name: str
    version: int
    plan: PlanV1
    image: ImageInfo | None = None
    has_extraction: bool
    issues: list[Issue]


class SaveProjectRequest(Model):
    version: Annotated[int, Field(ge=1, le=2**63 - 1)]
    plan: PlanV1


class SaveProjectResponse(Model):
    version: int
    issues: list[Issue]


class CalibrationInput(Model):
    a: PxPoint
    b: PxPoint
    length_mm: Annotated[int, Field(ge=100, le=100_000)]


class ExtractRequest(Model):
    indoor_ping: float | None = Field(None, gt=0, le=500)
    title_ping: float | None = Field(None, gt=0, le=800)
    public_ratio_pct: float | None = Field(None, ge=0, lt=80)

    @model_validator(mode="after")
    def validate_area(self) -> ExtractRequest:
        if (self.title_ping is None) != (self.public_ratio_pct is None):
            raise ValueError("請輸入權狀坪數與公設比")
        if self.indoor_ping is not None and self.title_ping is not None:
            raise ValueError("請擇一輸入室內或權狀坪數")
        return self

    @property
    def target_indoor_ping(self) -> float | None:
        if self.title_ping is not None and self.public_ratio_pct is not None:
            return self.title_ping * (1 - self.public_ratio_pct / 100)
        return self.indoor_ping

    crop: Crop | None = None
    calibration: CalibrationInput | None = None
    """Two image points and their real distance. Replays stored observations (no paid call)."""
    units: Literal["mm", "cm"] | None = None
    """Unit of unsuffixed dimension numbers when ambiguous. Replays stored observations."""


class Charge(Model):
    """Credits metered for an AI call (absent when billing is disabled)."""

    feature: str
    credits: int
    status: Literal["held", "committed", "refunded"]
    """``refunded`` for cache hits, replays and failures."""
    balance: int


class ExtractResponse(Model):
    plan: PlanV1
    """Draft only — not saved until the client PUTs it."""
    warnings: list[PlanWarning]
    needs_calibration: bool
    issues: list[Issue]
    cached: bool
    replayed: bool
    charge: Charge | None = None


class LimitsInfo(Model):
    max_upload_bytes: int
    max_image_pixels: int
    max_image_edge: int
    project_extraction_limit: int
    daily_extraction_limit: int
    daily_autolayout_limit: int
    extraction_timeout_s: float


class ReconstructionConfig(Model):
    enabled: bool
    provider: str
    model: str
    video_supported: bool
    """False when ffmpeg/ffprobe are unavailable: photos only."""
    blender_enabled: bool
    """True when BLENDER_BIN is set: model Blender scripts are executed to produce GLB/.blend."""
    max_images: int
    max_video_seconds: float
    max_upload_bytes: int


class ConfigResponse(Model):
    schema_id: str
    provider: str
    model: str
    extraction_enabled: bool
    access_code_required: bool
    retention_days: int
    limits: LimitsInfo
    reconstruction: ReconstructionConfig
    billing_enabled: bool


class HealthResponse(Model):
    status: Literal["ok", "degraded"]
    db: bool
    storage: bool


class ScanResponse(SaveProjectResponse):
    plan: PlanV1
    warnings: list[PlanWarning]


class CatalogPage(Model):
    items: list[CatalogItem]
    total: int
    limit: int
    offset: int


class CatalogFacets(Model):
    styles: list[str]
    categories: list[str]
    room_groups: list[str]
    room_counts: dict[str, int] = Field(default_factory=dict)


# --- accounts / credits / payments -----------------------------------------


class CreateAccountResponse(Model):
    id: str
    account_token: str
    """Keep secret; send as header ``X-Account-Token``. Shown once, not recoverable."""
    plan: str
    balance: int


class LedgerEntry(Model):
    seq: int
    delta: int
    balance_after: int
    kind: Literal["grant", "purchase", "hold", "refund", "adjust"]
    feature: str | None = None
    ref: str | None = None
    created_at: str


class AccountResponse(Model):
    id: str
    plan: str
    plan_expires_at: str | None = None
    balance: int
    entitlements: PlanEntitlements
    feature_costs: dict[str, int]
    """Credits per AI feature for this account's plan."""
    recent: list[LedgerEntry]


class PricingResponse(Model):
    billing_enabled: bool
    currency: Literal["TWD"] = "TWD"
    feature_costs: dict[str, int]
    plans: list[PlanEntitlements]
    products: list[Product]
    payment_provider: str


class CheckoutRequestBody(Model):
    product_id: Annotated[str, Field(min_length=1, max_length=40)]
    provider: Annotated[str, Field(pattern=r"^[a-z_]{2,20}$")] | None = None
    """payuni (default, PAYMENT_PROVIDER) | ecpay | stripe."""


class CheckoutResponse(Model):
    order_id: str
    provider: str
    amount_twd: int
    method: Literal["POST_FORM", "REDIRECT"]
    action_url: str
    """Browser posts ``fields`` to this URL (hosted payment page)."""
    fields: dict[str, str]


class OrderResponse(Model):
    id: str
    product_id: str
    provider: str
    amount_twd: int
    credits: int
    status: Literal["pending", "paid", "failed"]
    created_at: str
    paid_at: str | None = None


# --- reconstruction / 3D model jobs -----------------------------------------


class AssetInfo(Model):
    id: str
    kind: AssetKind
    content_type: str
    size_bytes: int
    url: str
    """``GET`` with ``X-Edit-Token`` (private, no-store)."""


class CrossCheckMismatch(Model):
    subject: str
    """``overall`` or ``room:<name>``."""
    source: Literal["geometry", "glb"]
    dimension: Literal["width", "depth", "height"]
    plan_mm: int
    model_mm: int
    diff_mm: int
    diff_pct: float


class CrossCheck(Model):
    """Model 3D output vs the plan (source of truth). Mismatches never change the plan."""

    tolerance_pct: float
    tolerance_mm: int
    plan_version: int | None = None
    """Saved plan version compared against (null: an unsaved draft sent with the request)."""
    compared: int
    mismatches: list[CrossCheckMismatch]
    unmatched_rooms: list[str]
    warnings: list[PlanWarning]
    ok: bool


class JobUsage(Model):
    input_tokens: int | None = None
    output_tokens: int | None = None


class JobResult(Model):
    custom_furniture_id: Id | None = None
    custom_furniture: CustomFurnitureItem | None = None
    plan: PlanV1 | None = None
    """Photo/video jobs: an editable draft (not saved; PUT it like an /extract draft)."""
    warnings: list[PlanWarning] = Field(default_factory=list)
    issues: list[Issue] = Field(default_factory=list)
    confidence: float | None = None
    estimated_error_mm: int | None = None
    assets: list[AssetInfo] = Field(default_factory=list)
    blender: Literal["executed", "stored", "failed", "none"] = "none"
    cross_check: CrossCheck | None = None
    usage: JobUsage | None = None


class JobError(Model):
    code: str
    message: str


JobKind = Literal["photos_3d", "video_3d", "floorplan_3d", "photo3d"]
JobStatus = Literal["queued", "running", "succeeded", "failed"]


class JobResponse(Model):
    id: str
    kind: JobKind
    status: JobStatus
    created_at: str
    updated_at: str
    frame_count: int | None = None
    plan_version: int | None = None
    result: JobResult | None = None
    error: JobError | None = None
    charge: Charge | None = None
    status_url: str


class Model3DRequest(Model):
    use_image: bool = True
    """Send the project's floor plan image along with the plan JSON."""
    plan: PlanV1 | None = None
    """Optional draft override. Both saved plan and draft require geometry and a confirmed scale."""


# --- security / privacy (docs/SECURITY.md) ---------------------------------------


class SignedLinkRequest(Model):
    asset_id: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")] | None = None
    """Omit for the project's floor plan image."""


class SignedLinkResponse(Model):
    url: str
    """Relative, short-lived download URL bound to this project + file; no header needed."""
    expires_at: int
    """Unix seconds."""


class RotateTokenResponse(Model):
    edit_token: str
    """The new token; the previous one (and links signed for it) stop working immediately."""


class PrivacyResponse(Model):
    lang: Literal["zh-TW"] = "zh-TW"
    version: str
    retention_days: int
    """Inactive projects without an account are deleted after this many days."""
    account_retention_days: int
    ai_providers: list[str]
    """Providers that may receive uploads with the current server configuration."""
    markdown: str
    """The full notice (docs/PRIVACY_zh-TW.md)."""


class LayoutNeeds(Model):
    model_config = ConfigDict(strict=True)
    wfh_desk: bool
    dining_seats: Annotated[int, Field(ge=0, le=8)]
    storage: Literal["low", "normal", "high"]
    guest_bed: bool = False
    kids_room: bool = False


class LayoutRequest(Model):
    model_config = ConfigDict(strict=True)
    household: Literal["single", "couple", "family_kids", "elderly"]
    style: Literal["modern", "nordic", "japanese", "industrial", "minimal"]
    needs: LayoutNeeds
    budget_tier: Literal["low", "mid", "high"] = "mid"
    room_ids: list[Id] | None = Field(default=None, min_length=1, max_length=50)
    replace_existing: bool = False
    variants: Annotated[int, Field(ge=1, le=3)] = 3


class LayoutWarning(Model):
    code: Literal["ITEM_DROPPED", "RULE_FALLBACK", "NO_ITEMS"]
    room_id: Id | None = None
    message: str


class RoomCount(Model):
    room_id: Id
    placed: int
    dropped: int


class LayoutVariant(Model):
    id: Id
    name: str
    summary: str
    furniture: list[FurnitureInstance]
    replaced_ids: list[Id]
    per_room: list[RoomCount]
    warnings: list[LayoutWarning]


class LayoutUsage(JobUsage):
    cached_input_tokens: int
    estimated_usd: float


class LayoutResponse(Model):
    version: int
    variants: list[LayoutVariant]
    skipped_rooms: list[Id]
    provider: str
    usage: LayoutUsage | None = None
    charge: Charge | None = None
