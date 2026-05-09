"""
Furniture and Material catalog ORM models.
"""
from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Enum, Float, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(tz=timezone.utc)


# ── Enums ──────────────────────────────────────────────────────────────────────

class FurnitureCategory(str, enum.Enum):
    sofa = "sofa"
    chair = "chair"
    table = "table"
    bed = "bed"
    storage = "storage"
    lighting = "lighting"
    decoration = "decoration"
    other = "other"


class MaterialCategory(str, enum.Enum):
    wood = "wood"
    tile = "tile"
    paint = "paint"
    concrete = "concrete"
    carpet = "carpet"
    metal = "metal"
    glass = "glass"
    other = "other"


# ── FurnitureItem ──────────────────────────────────────────────────────────────

class FurnitureItem(Base):
    __tablename__ = "furniture_items"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    category: Mapped[FurnitureCategory] = mapped_column(
        Enum(FurnitureCategory, name="furniture_category"),
        nullable=False,
        index=True,
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Asset URLs / S3 keys
    thumbnail_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    model_url: Mapped[str | None] = mapped_column(
        String(1024), nullable=True, comment="S3 key for the GLB model file"
    )

    # Physical dimensions in centimetres
    width_cm: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    depth_cm: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    height_cm: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    # Flexible metadata / search tags stored as a JSON array of strings
    tags: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<FurnitureItem id={self.id} name={self.name!r} category={self.category}>"


# ── Material ───────────────────────────────────────────────────────────────────

class Material(Base):
    __tablename__ = "materials"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    category: Mapped[MaterialCategory] = mapped_column(
        Enum(MaterialCategory, name="material_category"),
        nullable=False,
        index=True,
    )

    # Texture map S3 keys / URLs
    thumbnail_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    albedo_map_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    normal_map_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    roughness_map_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    metalness_map_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)

    # UV tiling factors
    tiling_u: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    tiling_v: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Material id={self.id} name={self.name!r} category={self.category}>"
