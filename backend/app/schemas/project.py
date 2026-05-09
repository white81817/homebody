"""
Pydantic v2 schemas for Project endpoints.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


# ── Request schemas ────────────────────────────────────────────────────────────

class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: Optional[str] = Field(default=None, max_length=2000)


class ProjectUpdate(BaseModel):
    """Full or partial update of a project's floor plan (with optimistic lock)."""
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    description: Optional[str] = Field(default=None, max_length=2000)
    floor_plan: Optional[Dict[str, Any]] = None
    is_public: Optional[bool] = None


class ProjectSave(BaseModel):
    """
    Dedicated payload for saving the floor plan.
    The *version* field enables optimistic concurrency control:
    the server rejects the save if its stored version != submitted version.
    """
    floor_plan: Dict[str, Any]
    version: int = Field(ge=1, description="Client's last-known project version")


class ProjectMetaUpdate(BaseModel):
    """Lightweight meta-only update (name / description / is_public)."""
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    description: Optional[str] = Field(default=None, max_length=2000)
    is_public: Optional[bool] = None


# ── Response schemas ───────────────────────────────────────────────────────────

class ProjectRead(BaseModel):
    """Summary representation – no floor_plan body (for list views)."""
    model_config = {"from_attributes": True}

    id: uuid.UUID
    name: str
    description: Optional[str]
    thumbnail_url: Optional[str]
    is_public: bool
    version: int
    created_at: datetime
    updated_at: datetime


class ProjectDetail(ProjectRead):
    """Full representation including the floor_plan JSON."""
    floor_plan: Dict[str, Any]


class ProjectList(BaseModel):
    items: List[ProjectRead]
    total: int
    page: int
    page_size: int


class ShareTokenResponse(BaseModel):
    share_token: str
    share_url: str
