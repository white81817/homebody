"""
Pydantic v2 schemas for Furniture and Material catalog endpoints.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from app.models.catalog import FurnitureCategory, MaterialCategory


# ── Furniture schemas ──────────────────────────────────────────────────────────

class FurnitureCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    category: FurnitureCategory
    description: Optional[str] = None
    thumbnail_url: Optional[str] = None
    model_url: Optional[str] = None
    width_cm: float = Field(ge=0)
    depth_cm: float = Field(ge=0)
    height_cm: float = Field(ge=0)
    tags: List[str] = Field(default_factory=list)


class FurnitureRead(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    name: str
    category: FurnitureCategory
    description: Optional[str]
    thumbnail_url: Optional[str]
    model_url: Optional[str]
    width_cm: float
    depth_cm: float
    height_cm: float
    tags: List[Any]
    is_active: bool
    created_at: datetime
    updated_at: datetime


class FurnitureList(BaseModel):
    items: List[FurnitureRead]
    total: int
    page: int
    page_size: int
    has_next: bool = False


# ── Material schemas ───────────────────────────────────────────────────────────

class MaterialCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    category: MaterialCategory
    thumbnail_url: Optional[str] = None
    albedo_map_url: Optional[str] = None
    normal_map_url: Optional[str] = None
    roughness_map_url: Optional[str] = None
    metalness_map_url: Optional[str] = None
    tiling_u: float = Field(default=1.0, ge=0.01)
    tiling_v: float = Field(default=1.0, ge=0.01)


class MaterialRead(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    name: str
    category: MaterialCategory
    thumbnail_url: Optional[str]
    albedo_map_url: Optional[str]
    normal_map_url: Optional[str]
    roughness_map_url: Optional[str]
    metalness_map_url: Optional[str]
    tiling_u: float
    tiling_v: float
    is_active: bool
    created_at: datetime
    updated_at: datetime


class MaterialList(BaseModel):
    items: List[MaterialRead]
    total: int
    page: int
    page_size: int
    has_next: bool = False
