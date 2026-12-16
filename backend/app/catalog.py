"""Furniture records shared by the offline importer and read-only catalogue API."""

from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, HttpUrl, StringConstraints, UrlConstraints

from .plan.schema import FurnitureLength, Id, Model

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Link = Annotated[HttpUrl, UrlConstraints(allowed_schemes=["https"])]


class ParametricModel(Model):
    kind: Literal["parametric"]
    primitive: Literal["box", "sofa", "bed", "shelf", "table", "chair", "wardrobe", "desk", "lamp"]
    params: dict[Id, float | bool | Text] = Field(default_factory=dict, max_length=32)


class AssetModel(Model):
    kind: Literal["asset"]
    url: Link
    license: Literal["CC0", "CC-BY"]
    attribution: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class CatalogItem(Model):
    id: Id
    slug: Annotated[str, Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=100)]
    name_zh: Text
    name_original: Text
    brand: Text
    retailer: Text
    category: Text
    style_tags: list[Text] = Field(min_length=1, max_length=20)
    width_mm: FurnitureLength
    depth_mm: FurnitureLength
    height_mm: FurnitureLength
    price: Annotated[int, Field(ge=0, le=100_000_000)]
    currency: Literal["TWD"]
    product_url: Link
    model: ParametricModel | AssetModel
    source: Text
    external_id: Text
    dims_verified: bool = False
    price_verified: bool = False
    updated_at: AwareDatetime
