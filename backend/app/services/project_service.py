"""
Business logic for Project operations.
"""
from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timezone
from typing import Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.project import Project
from app.schemas.project import ProjectCreate, ProjectMetaUpdate, ProjectSave

settings = get_settings()


# ── Default floor-plan template ────────────────────────────────────────────────

def _default_floor_plan(project_id: uuid.UUID, name: str) -> dict:
    """
    Return a fully-initialized empty floor plan for a new project.
    All coordinate values are in centimetres; grid snap is 10 cm.
    """
    now = datetime.now(tz=timezone.utc).isoformat()
    return {
        "id": str(project_id),
        "version": 1,
        "meta": {
            "name": name,
            "unit": "metric",
            "gridSize": 10,
            "createdAt": now,
            "updatedAt": now,
        },
        "walls": [],
        "rooms": [],
        "openings": [],      # doors, windows
        "furniture": [],
        "materials": [],
    }


# ── Project CRUD helpers ───────────────────────────────────────────────────────

async def create_project(
    db: AsyncSession,
    user_id: uuid.UUID,
    data: ProjectCreate,
) -> Project:
    """Create a new project with an empty floor plan."""
    project_id = uuid.uuid4()
    floor_plan = _default_floor_plan(project_id, data.name)

    project = Project(
        id=project_id,
        user_id=user_id,
        name=data.name,
        description=data.description,
        floor_plan=floor_plan,
        version=1,
    )
    db.add(project)
    await db.flush()   # get DB-generated timestamps without committing yet
    await db.refresh(project)
    return project


async def get_project_or_404(
    db: AsyncSession,
    project_id: uuid.UUID,
) -> Project:
    """Fetch a project by id; raise 404 if not found."""
    result = await db.execute(
        select(Project).where(Project.id == project_id)
    )
    project = result.scalar_one_or_none()
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project {project_id} not found",
        )
    return project


async def get_user_project_or_403(
    db: AsyncSession,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
) -> Project:
    """
    Fetch a project; raise 404 if missing, 403 if the project belongs to a
    different user.
    """
    project = await get_project_or_404(db, project_id)
    if project.user_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this project",
        )
    return project


async def save_project(
    db: AsyncSession,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: ProjectSave,
) -> Project:
    """
    Save a floor plan with optimistic locking.

    If the stored version != payload.version, raise 409 Conflict so the client
    can merge/refresh before re-submitting.
    """
    project = await get_user_project_or_403(db, project_id, user_id)

    if project.version != payload.version:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Version conflict: server has version {project.version}, "
                f"client submitted version {payload.version}. "
                "Please refresh and retry."
            ),
        )

    # Increment version and persist
    new_version = project.version + 1
    floor_plan = dict(payload.floor_plan)
    floor_plan.setdefault("meta", {})
    floor_plan["meta"]["updatedAt"] = datetime.now(tz=timezone.utc).isoformat()

    project.floor_plan = floor_plan
    project.version = new_version
    project.updated_at = datetime.now(tz=timezone.utc)

    await db.flush()
    await db.refresh(project)
    return project


async def update_project_meta(
    db: AsyncSession,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    data: ProjectMetaUpdate,
) -> Project:
    """Update non-floor-plan fields (name, description, is_public)."""
    project = await get_user_project_or_403(db, project_id, user_id)

    if data.name is not None:
        project.name = data.name
        # Also keep meta.name in sync
        fp = dict(project.floor_plan)
        fp.setdefault("meta", {})
        fp["meta"]["name"] = data.name
        project.floor_plan = fp

    if data.description is not None:
        project.description = data.description

    if data.is_public is not None:
        project.is_public = data.is_public

    project.updated_at = datetime.now(tz=timezone.utc)
    await db.flush()
    await db.refresh(project)
    return project


async def delete_project(
    db: AsyncSession,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
) -> None:
    """Delete a project owned by *user_id*."""
    project = await get_user_project_or_403(db, project_id, user_id)
    await db.delete(project)
    await db.flush()


async def duplicate_project(
    db: AsyncSession,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
) -> Project:
    """Clone a project, resetting version to 1 and clearing share settings."""
    source = await get_user_project_or_403(db, project_id, user_id)

    new_id = uuid.uuid4()
    new_floor_plan = dict(source.floor_plan)
    new_floor_plan["id"] = str(new_id)
    now = datetime.now(tz=timezone.utc).isoformat()
    new_floor_plan.setdefault("meta", {})
    new_floor_plan["meta"]["createdAt"] = now
    new_floor_plan["meta"]["updatedAt"] = now
    new_floor_plan["meta"]["name"] = f"{source.name} (copy)"
    new_floor_plan["version"] = 1

    clone = Project(
        id=new_id,
        user_id=user_id,
        name=f"{source.name} (copy)",
        description=source.description,
        floor_plan=new_floor_plan,
        is_public=False,
        share_token=None,
        version=1,
    )
    db.add(clone)
    await db.flush()
    await db.refresh(clone)
    return clone


async def generate_share_token(
    db: AsyncSession,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
) -> Tuple[Project, str]:
    """
    Generate (or regenerate) a share token for a project.
    Returns (updated_project, share_url).
    """
    project = await get_user_project_or_403(db, project_id, user_id)

    token = secrets.token_urlsafe(32)
    project.share_token = token
    project.is_public = True
    project.updated_at = datetime.now(tz=timezone.utc)

    await db.flush()
    await db.refresh(project)

    share_url = f"{settings.FRONTEND_URL}/shared/{token}"
    return project, share_url


async def list_user_projects(
    db: AsyncSession,
    user_id: uuid.UUID,
    page: int = 1,
    page_size: int = 20,
) -> Tuple[list[Project], int]:
    """Return a paginated list of projects for *user_id* and the total count."""
    offset = (page - 1) * page_size

    total_result = await db.execute(
        select(func.count()).where(Project.user_id == user_id)
    )
    total: int = total_result.scalar_one()

    projects_result = await db.execute(
        select(Project)
        .where(Project.user_id == user_id)
        .order_by(Project.updated_at.desc())
        .offset(offset)
        .limit(page_size)
    )
    projects = list(projects_result.scalars().all())

    return projects, total
