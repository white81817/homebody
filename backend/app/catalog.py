"""Furniture records shared by the offline importer and read-only catalogue API."""

import json
import sqlite3
import unicodedata
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    Field,
    HttpUrl,
    StringConstraints,
    TypeAdapter,
    UrlConstraints,
    field_validator,
)

from .db import Database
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

    @field_validator("id")
    @classmethod
    def routable_id(cls, value: str) -> str:
        if value == "facets":
            raise ValueError("reserved catalog route")
        return value


SEED = Path(__file__).resolve().parents[1] / "fixtures" / "catalog.json"


def _search_key(value: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", value.casefold()) if not unicodedata.combining(c))


class Catalog:
    def __init__(self, db: Database):
        self.db = db

    def seed(self):
        self.upsert(TypeAdapter(list[CatalogItem]).validate_json(SEED.read_bytes()), seed=True)

    def upsert(self, items: list[CatalogItem], *, seed=False, dry_run=False) -> tuple[int, int]:
        """One transaction. Preserve placement IDs across changes to an upstream record."""
        inserted = updated = 0
        seen = set()
        with self.db.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            for row, item in enumerate(items, 1):
                key = (item.source, item.external_id)
                if key in seen:
                    raise ValueError(f"row {row}: duplicate source and external_id")
                seen.add(key)
                existing = c.execute(
                    "SELECT id FROM catalog WHERE source=? AND external_id=?", key
                ).fetchone()
                if existing:
                    if seed:
                        continue
                    item = item.model_copy(update={"id": existing["id"]})
                    updated += 1
                else:
                    inserted += 1
                search = _search_key(
                    " ".join(
                        [
                            item.name_zh,
                            item.name_original,
                            item.slug,
                            item.brand,
                            item.retailer,
                            item.category,
                            item.external_id,
                            *item.style_tags,
                        ]
                    )
                )
                try:
                    c.execute(
                        "INSERT INTO catalog(id,slug,source,external_id,search_text,item_json)"
                        " VALUES(?,?,?,?,?,?) ON CONFLICT(source,external_id) DO UPDATE SET"
                        " slug=excluded.slug,search_text=excluded.search_text,item_json=excluded.item_json",
                        (item.id, item.slug, *key, search, item.model_dump_json(by_alias=True)),
                    )
                except sqlite3.IntegrityError as exc:
                    raise ValueError(f"row {row}: id or slug already in use") from exc
            c.execute("ROLLBACK" if dry_run else "COMMIT")
        return inserted, updated

    def get(self, item_id: str) -> CatalogItem | None:
        with self.db.conn() as c:
            row = c.execute("SELECT item_json FROM catalog WHERE id=?", (item_id,)).fetchone()
        return CatalogItem.model_validate_json(row[0]) if row else None

    def contains_all(self, ids: set[str]) -> bool:
        with self.db.conn() as c:
            count = c.execute(
                "SELECT count(*) FROM catalog WHERE id IN (SELECT value FROM json_each(?))",
                (json.dumps(sorted(ids)),),
            ).fetchone()[0]
        return count == len(ids)

    def facets(self) -> tuple[list[str], list[str]]:
        with self.db.conn() as c:
            styles = c.execute(
                "SELECT DISTINCT value FROM catalog,json_each(item_json,'$.styleTags') ORDER BY 1"
            )
            categories = c.execute(
                "SELECT DISTINCT json_extract(item_json,'$.category') FROM catalog ORDER BY 1"
            )
            return [row[0] for row in styles], [row[0] for row in categories]

    def search(
        self,
        *,
        style: str | None,
        category: str | None,
        q: str | None,
        min_price: int | None,
        max_price: int | None,
        limit: int,
        offset: int,
    ) -> tuple[list[CatalogItem], int]:
        clauses = []
        args = []
        for clause, value in [
            ("? IN (SELECT value FROM json_each(item_json,'$.styleTags'))", style),
            ("json_extract(item_json,'$.category')=?", category),
            ("instr(search_text,?)>0", _search_key(q.strip()) if q else None),
            ("json_extract(item_json,'$.price')>=?", min_price),
            ("json_extract(item_json,'$.price')<=?", max_price),
        ]:
            if value is not None:
                clauses.append(clause)
                args.append(value)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self.db.conn() as c:
            c.execute("BEGIN")
            total = c.execute("SELECT count(*) FROM catalog" + where, args).fetchone()[0]
            rows = c.execute(
                "SELECT item_json FROM catalog" + where + " ORDER BY slug LIMIT ? OFFSET ?",
                [*args, limit, offset],
            ).fetchall()
        return [CatalogItem.model_validate_json(row[0]) for row in rows], total
