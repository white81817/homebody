"""
Pydantic v2 schemas for Render Job endpoints.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator

from app.models.render_job import RenderStatus


# ── Default render settings ────────────────────────────────────────────────────

DEFAULT_RENDER_SETTINGS: Dict[str, Any] = {
    "width": 2048,
    "height": 1536,
    "quality": "high",
    "samples": 128,
    "camera": {
        "fov": 60,
        "position": [0, 5, 10],
        "target": [0, 0, 0],
    },
    "ambient_intensity": 0.5,
    "shadow": True,
}


# ── Request schemas ────────────────────────────────────────────────────────────

class RenderCreate(BaseModel):
    project_id: uuid.UUID
    tier: int = Field(default=1, ge=1, le=2)
    settings: Dict[str, Any] = Field(default_factory=lambda: dict(DEFAULT_RENDER_SETTINGS))

    @field_validator("settings", mode="before")
    @classmethod
    def apply_defaults(cls, v: Dict[str, Any]) -> Dict[str, Any]:
        """Merge submitted settings over the defaults."""
        merged = dict(DEFAULT_RENDER_SETTINGS)
        if v:
            merged.update(v)
        return merged


# ── Response schemas ───────────────────────────────────────────────────────────

class RenderJobRead(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    project_id: uuid.UUID
    user_id: uuid.UUID
    tier: int
    status: RenderStatus
    settings: Dict[str, Any]
    output_url: Optional[str]
    error_message: Optional[str]
    created_at: datetime
    completed_at: Optional[datetime]


# Alias – used by the polling endpoint
RenderJobStatus = RenderJobRead


class RenderJobList(BaseModel):
    items: List[RenderJobRead]
    total: int
