"""
Business logic for RenderJob operations.
"""
from __future__ import annotations

import uuid
from typing import Tuple

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.project import Project
from app.models.render_job import RenderJob, RenderStatus
from app.schemas.render import RenderCreate


# ── Helpers ────────────────────────────────────────────────────────────────────

async def _get_job_or_404(db: AsyncSession, job_id: uuid.UUID) -> RenderJob:
    result = await db.execute(select(RenderJob).where(RenderJob.id == job_id))
    job = result.scalar_one_or_none()
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Render job {job_id} not found",
        )
    return job


# ── Service functions ──────────────────────────────────────────────────────────

async def create_render_job(
    db: AsyncSession,
    user_id: uuid.UUID,
    payload: RenderCreate,
) -> RenderJob:
    """
    Validate that the project exists and belongs to the user, then create a
    RenderJob record with status=queued.

    The caller is responsible for enqueuing the Celery task after this
    function returns (so we have a valid job.id).
    """
    # Verify project ownership
    result = await db.execute(
        select(Project).where(
            Project.id == payload.project_id,
            Project.user_id == user_id,
        )
    )
    project = result.scalar_one_or_none()
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project {payload.project_id} not found or access denied",
        )

    job = RenderJob(
        id=uuid.uuid4(),
        project_id=payload.project_id,
        user_id=user_id,
        tier=payload.tier,
        status=RenderStatus.queued,
        settings=payload.settings,
    )
    db.add(job)
    await db.flush()
    await db.refresh(job)
    return job


async def get_job_status(
    db: AsyncSession,
    job_id: uuid.UUID,
    user_id: uuid.UUID,
) -> RenderJob:
    """Fetch a render job, verifying ownership."""
    job = await _get_job_or_404(db, job_id)
    if job.user_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this render job",
        )
    return job


async def list_project_renders(
    db: AsyncSession,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    page: int = 1,
    page_size: int = 20,
) -> Tuple[list[RenderJob], int]:
    """List render jobs for a project (user must own the project)."""
    # Verify project ownership
    proj_result = await db.execute(
        select(Project).where(
            Project.id == project_id,
            Project.user_id == user_id,
        )
    )
    project = proj_result.scalar_one_or_none()
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project {project_id} not found or access denied",
        )

    offset = (page - 1) * page_size

    total_result = await db.execute(
        select(func.count()).where(RenderJob.project_id == project_id)
    )
    total: int = total_result.scalar_one()

    jobs_result = await db.execute(
        select(RenderJob)
        .where(RenderJob.project_id == project_id)
        .order_by(RenderJob.created_at.desc())
        .offset(offset)
        .limit(page_size)
    )
    jobs = list(jobs_result.scalars().all())

    return jobs, total
