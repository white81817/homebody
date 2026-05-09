"""
Project CRUD endpoints:
  GET    /projects                        list user's projects
  POST   /projects                        create project
  GET    /projects/{id}                   get full project
  PUT    /projects/{id}                   save floor plan (with optimistic lock)
  PATCH  /projects/{id}/meta             update name/description/is_public
  DELETE /projects/{id}                   delete
  POST   /projects/{id}/duplicate         clone
  POST   /projects/{id}/share             generate share link
  GET    /projects/shared/{share_token}   public read-only (no auth)
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.project import Project
from app.models.user import User
from app.schemas.project import (
    ProjectCreate,
    ProjectDetail,
    ProjectList,
    ProjectMetaUpdate,
    ProjectRead,
    ProjectSave,
    ShareTokenResponse,
)
from app.services import project_service

router = APIRouter(prefix="/projects", tags=["projects"])


# ── List projects ──────────────────────────────────────────────────────────────

@router.get(
    "",
    response_model=ProjectList,
    summary="List the current user's projects (paginated)",
)
async def list_projects(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProjectList:
    projects, total = await project_service.list_user_projects(
        db, current_user.id, page, page_size
    )
    return ProjectList(
        items=[ProjectRead.model_validate(p) for p in projects],
        total=total,
        page=page,
        page_size=page_size,
    )


# ── Create project ─────────────────────────────────────────────────────────────

@router.post(
    "",
    response_model=ProjectDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new empty project",
)
async def create_project(
    body: ProjectCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProjectDetail:
    project = await project_service.create_project(db, current_user.id, body)
    return ProjectDetail.model_validate(project)


# ── Public shared view (no auth — must come BEFORE /{id} to avoid routing clash) ──

@router.get(
    "/shared/{share_token}",
    response_model=ProjectDetail,
    summary="Read-only public view of a shared project (no authentication required)",
)
async def get_shared_project(
    share_token: str,
    db: AsyncSession = Depends(get_db),
) -> ProjectDetail:
    result = await db.execute(
        select(Project).where(
            Project.share_token == share_token,
            Project.is_public.is_(True),
        )
    )
    project = result.scalar_one_or_none()
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Shared project not found or link has been disabled",
        )
    return ProjectDetail.model_validate(project)


# ── Get single project ─────────────────────────────────────────────────────────

@router.get(
    "/{project_id}",
    response_model=ProjectDetail,
    summary="Fetch a project including its full floor-plan JSON",
)
async def get_project(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProjectDetail:
    project = await project_service.get_user_project_or_403(
        db, project_id, current_user.id
    )
    return ProjectDetail.model_validate(project)


# ── Save floor plan (optimistic lock) ─────────────────────────────────────────

@router.put(
    "/{project_id}",
    response_model=ProjectDetail,
    summary="Save the floor plan; requires client to pass current version for optimistic locking",
)
async def save_project(
    project_id: uuid.UUID,
    body: ProjectSave,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProjectDetail:
    project = await project_service.save_project(
        db, project_id, current_user.id, body
    )
    return ProjectDetail.model_validate(project)


# ── Update metadata ────────────────────────────────────────────────────────────

@router.patch(
    "/{project_id}/meta",
    response_model=ProjectRead,
    summary="Update project name, description, or is_public flag",
)
async def update_project_meta(
    project_id: uuid.UUID,
    body: ProjectMetaUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProjectRead:
    project = await project_service.update_project_meta(
        db, project_id, current_user.id, body
    )
    return ProjectRead.model_validate(project)


# ── Delete project ─────────────────────────────────────────────────────────────

@router.delete(
    "/{project_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_model=None,
    response_class=Response,
    summary="Delete a project",
)
async def delete_project(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    await project_service.delete_project(db, project_id, current_user.id)


# ── Duplicate project ──────────────────────────────────────────────────────────

@router.post(
    "/{project_id}/duplicate",
    response_model=ProjectDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Clone a project (creates a copy owned by the current user)",
)
async def duplicate_project(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProjectDetail:
    project = await project_service.duplicate_project(
        db, project_id, current_user.id
    )
    return ProjectDetail.model_validate(project)


# ── Generate share link ────────────────────────────────────────────────────────

@router.post(
    "/{project_id}/share",
    response_model=ShareTokenResponse,
    summary="Generate (or regenerate) a public share link for a project",
)
async def share_project(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ShareTokenResponse:
    project, share_url = await project_service.generate_share_token(
        db, project_id, current_user.id
    )
    return ShareTokenResponse(
        share_token=project.share_token,  # type: ignore[arg-type]
        share_url=share_url,
    )
