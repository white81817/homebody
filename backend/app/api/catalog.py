"""Public, read-only furniture catalogue."""

from typing import Annotated

from fastapi import APIRouter, Query, Request

from ..catalog import Catalog, CatalogItem
from ..errors import ApiError
from .models import CatalogFacets, CatalogPage

router = APIRouter(prefix="/api/catalog", tags=["catalog"])
Filter = Annotated[str | None, Query(max_length=120)]
Price = Annotated[int | None, Query(ge=0, le=100_000_000)]


@router.get("")
def search(
    request: Request,
    style: Filter = None,
    category: Filter = None,
    room_group: Filter = None,
    q: Filter = None,
    min_price: Price = None,
    max_price: Price = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=100_000_000)] = 0,
) -> CatalogPage:
    if min_price is not None and max_price is not None and min_price > max_price:
        raise ApiError(422, "INVALID_RANGE", "最低價格不可高於最高價格。")
    catalog: Catalog = request.app.state.catalog
    items, total = catalog.search(
        style=style,
        category=category,
        room_group=room_group,
        q=q,
        min_price=min_price,
        max_price=max_price,
        limit=limit,
        offset=offset,
    )
    return CatalogPage(items=items, total=total, limit=limit, offset=offset)


@router.get("/facets")
def facets(request: Request) -> CatalogFacets:
    styles, categories, groups = request.app.state.catalog.facets()
    return CatalogFacets(styles=styles, categories=categories, room_groups=list(groups), room_counts=groups)


@router.get("/{item_id}")
def detail(item_id: str, request: Request) -> CatalogItem:
    item = request.app.state.catalog.get(item_id)
    if item is None:
        raise ApiError(404, "NOT_FOUND", "找不到此家具。")
    return item
