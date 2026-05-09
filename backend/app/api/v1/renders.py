"""
Render job endpoints:
  POST /renders                    create a render job and enqueue Celery task
  GET  /renders/{job_id}/status    poll job status
  GET  /renders?project_id=xxx     list renders for a project
"""
from __future__ import annotations

import uuid
from typing import Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.user import User
from app.schemas.render import RenderCreate, RenderJobList, RenderJobRead, RenderJobStatus
from app.services import render_service

router = APIRouter(prefix="/renders", tags=["renders"])


# ── Create render job ──────────────────────────────────────────────────────────

@router.post(
    "",
    response_model=RenderJobRead,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Queue a render job for a project",
)
async def create_render(
    body: RenderCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RenderJobRead:
    job = await render_service.create_render_job(db, current_user.id, body)

    # Enqueue the appropriate Celery task (import here to avoid circular deps)
    from app.workers.celery_app import celery_app  # noqa: PLC0415

    job_id_str = str(job.id)
    if body.tier == 1:
        from app.workers.render_tier1 import render_tier1_task  # noqa: PLC0415
        render_tier1_task.apply_async(args=[job_id_str], task_id=job_id_str)
    else:
        from app.workers.render_tier2 import render_tier2_task  # noqa: PLC0415
        render_tier2_task.apply_async(args=[job_id_str], task_id=job_id_str)

    return RenderJobRead.model_validate(job)


# ── Poll job status ────────────────────────────────────────────────────────────

@router.get(
    "/{job_id}/status",
    response_model=RenderJobStatus,
    summary="Poll the status of a render job",
)
async def get_render_status(
    job_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RenderJobStatus:
    job = await render_service.get_job_status(db, job_id, current_user.id)
    return RenderJobRead.model_validate(job)


# ── List renders for a project ─────────────────────────────────────────────────

@router.get(
    "",
    response_model=RenderJobList,
    summary="List render jobs for a project",
)
async def list_renders(
    project_id: uuid.UUID = Query(..., description="Filter by project ID"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RenderJobList:
    jobs, total = await render_service.list_project_renders(
        db, project_id, current_user.id, page, page_size
    )
    return RenderJobList(
        items=[RenderJobRead.model_validate(j) for j in jobs],
        total=total,
    )
