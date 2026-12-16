"""Request/response models for /api (exported to TypeScript with the plan schema)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from ..catalog import CatalogItem
from ..plan.schema import Model, PlanV1, PlanWarning, PxPoint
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
    version: int
    plan: PlanV1


class SaveProjectResponse(Model):
    version: int
    issues: list[Issue]


class CalibrationInput(Model):
    a: PxPoint
    b: PxPoint
    length_mm: Annotated[int, Field(ge=100, le=100_000)]


class ExtractRequest(Model):
    calibration: CalibrationInput | None = None
    """Two image points and their real distance. Replays stored observations (no paid call)."""
    units: Literal["mm", "cm"] | None = None
    """Unit of unsuffixed dimension numbers when ambiguous. Replays stored observations."""


class ExtractResponse(Model):
    plan: PlanV1
    """Draft only — not saved until the client PUTs it."""
    warnings: list[PlanWarning]
    needs_calibration: bool
    issues: list[Issue]
    cached: bool
    replayed: bool


class LimitsInfo(Model):
    max_upload_bytes: int
    max_image_pixels: int
    max_image_edge: int
    project_extraction_limit: int
    daily_extraction_limit: int
    extraction_timeout_s: float


class ConfigResponse(Model):
    schema_id: str
    provider: str
    model: str
    extraction_enabled: bool
    access_code_required: bool
    retention_days: int
    limits: LimitsInfo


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
