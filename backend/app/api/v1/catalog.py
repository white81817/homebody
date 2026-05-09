"""
Catalog endpoints (furniture & materials):
  GET  /catalog/furniture           paginated + filter by category/search
  GET  /catalog/furniture/{id}      single item
  POST /catalog/furniture           create item (TODO: add admin guard)
  GET  /catalog/materials           paginated + filter by category
  GET  /catalog/materials/{id}      single material
  POST /catalog/materials           create material (TODO: add admin guard)
"""
from __future__ import annotations

import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.catalog import (
    FurnitureCategory,
    FurnitureItem,
    Material,
    MaterialCategory,
)
from app.schemas.catalog import (
    FurnitureCreate,
    FurnitureList,
    FurnitureRead,
    MaterialCreate,
    MaterialList,
    MaterialRead,
)

router = APIRouter(prefix="/catalog", tags=["catalog"])


# ── Furniture ──────────────────────────────────────────────────────────────────

@router.get(
    "/furniture",
    response_model=FurnitureList,
    summary="List furniture items with optional category filter and full-text search",
)
async def list_furniture(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=24, ge=1, le=100),
    category: Optional[FurnitureCategory] = Query(default=None),
    q: Optional[str] = Query(default=None, description="Search in name and description"),
    db: AsyncSession = Depends(get_db),
) -> FurnitureList:
    base_query = select(FurnitureItem).where(FurnitureItem.is_active.is_(True))

    if category is not None:
        base_query = base_query.where(FurnitureItem.category == category)

    if q:
        term = f"%{q}%"
        base_query = base_query.where(
            or_(
                FurnitureItem.name.ilike(term),
                FurnitureItem.description.ilike(term),
            )
        )

    # Total count (same filters, no pagination)
    count_query = select(func.count()).select_from(base_query.subquery())
    total_result = await db.execute(count_query)
    total: int = total_result.scalar_one()

    offset = (page - 1) * page_size
    items_result = await db.execute(
        base_query.order_by(FurnitureItem.name).offset(offset).limit(page_size)
    )
    items = list(items_result.scalars().all())

    return FurnitureList(
        items=[FurnitureRead.model_validate(i) for i in items],
        total=total,
        page=page,
        page_size=page_size,
        has_next=(offset + len(items)) < total,
    )


@router.get(
    "/furniture/{item_id}",
    response_model=FurnitureRead,
    summary="Get a single furniture item by ID",
)
async def get_furniture(
    item_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> FurnitureRead:
    result = await db.execute(
        select(FurnitureItem).where(
            FurnitureItem.id == item_id,
            FurnitureItem.is_active.is_(True),
        )
    )
    item = result.scalar_one_or_none()
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Furniture item {item_id} not found",
        )
    return FurnitureRead.model_validate(item)


# TODO: Protect with admin auth guard
@router.post(
    "/furniture",
    response_model=FurnitureRead,
    status_code=status.HTTP_201_CREATED,
    summary="[Admin] Create a new furniture item",
)
async def create_furniture(
    body: FurnitureCreate,
    db: AsyncSession = Depends(get_db),
) -> FurnitureRead:
    item = FurnitureItem(
        id=uuid.uuid4(),
        name=body.name,
        category=body.category,
        description=body.description,
        thumbnail_url=body.thumbnail_url,
        model_url=body.model_url,
        width_cm=body.width_cm,
        depth_cm=body.depth_cm,
        height_cm=body.height_cm,
        tags=body.tags,
        is_active=True,
    )
    db.add(item)
    await db.flush()
    await db.refresh(item)
    return FurnitureRead.model_validate(item)


# ── Materials ──────────────────────────────────────────────────────────────────

@router.get(
    "/materials",
    response_model=MaterialList,
    summary="List material swatches with optional category filter",
)
async def list_materials(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=24, ge=1, le=100),
    category: Optional[MaterialCategory] = Query(default=None),
    q: Optional[str] = Query(default=None, description="Search by name"),
    db: AsyncSession = Depends(get_db),
) -> MaterialList:
    base_query = select(Material).where(Material.is_active.is_(True))

    if category is not None:
        base_query = base_query.where(Material.category == category)

    if q:
        term = f"%{q}%"
        base_query = base_query.where(Material.name.ilike(term))

    count_query = select(func.count()).select_from(base_query.subquery())
    total_result = await db.execute(count_query)
    total: int = total_result.scalar_one()

    offset = (page - 1) * page_size
    items_result = await db.execute(
        base_query.order_by(Material.name).offset(offset).limit(page_size)
    )
    items = list(items_result.scalars().all())

    return MaterialList(
        items=[MaterialRead.model_validate(m) for m in items],
        total=total,
        page=page,
        page_size=page_size,
        has_next=(offset + len(items)) < total,
    )


@router.get(
    "/materials/{material_id}",
    response_model=MaterialRead,
    summary="Get a single material by ID",
)
async def get_material(
    material_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> MaterialRead:
    result = await db.execute(
        select(Material).where(
            Material.id == material_id,
            Material.is_active.is_(True),
        )
    )
    mat = result.scalar_one_or_none()
    if mat is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Material {material_id} not found",
        )
    return MaterialRead.model_validate(mat)


# TODO: Protect with admin auth guard
@router.post(
    "/materials",
    response_model=MaterialRead,
    status_code=status.HTTP_201_CREATED,
    summary="[Admin] Create a new material",
)
async def create_material(
    body: MaterialCreate,
    db: AsyncSession = Depends(get_db),
) -> MaterialRead:
    mat = Material(
        id=uuid.uuid4(),
        name=body.name,
        category=body.category,
        thumbnail_url=body.thumbnail_url,
        albedo_map_url=body.albedo_map_url,
        normal_map_url=body.normal_map_url,
        roughness_map_url=body.roughness_map_url,
        metalness_map_url=body.metalness_map_url,
        tiling_u=body.tiling_u,
        tiling_v=body.tiling_v,
        is_active=True,
    )
    db.add(mat)
    await db.flush()
    await db.refresh(mat)
    return MaterialRead.model_validate(mat)
