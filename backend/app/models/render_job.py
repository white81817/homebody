"""
RenderJob ORM model.
"""
from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(tz=timezone.utc)


class RenderStatus(str, enum.Enum):
    queued = "queued"
    processing = "processing"
    done = "done"
    failed = "failed"


class RenderJob(Base):
    __tablename__ = "render_jobs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Render tier: 1 = Puppeteer/Three.js, 2 = Blender (GPU)
    tier: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    status: Mapped[RenderStatus] = mapped_column(
        Enum(RenderStatus, name="render_status"),
        nullable=False,
        default=RenderStatus.queued,
        index=True,
    )

    # Render parameters (width, height, quality, camera, etc.)
    settings: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    # Populated once the render is complete
    output_url: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Relationships
    project: Mapped["Project"] = relationship("Project", back_populates="render_jobs")  # type: ignore[name-defined]
    user: Mapped["User"] = relationship("User", back_populates="render_jobs")  # type: ignore[name-defined]

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<RenderJob id={self.id} project_id={self.project_id} "
            f"tier={self.tier} status={self.status}>"
        )
