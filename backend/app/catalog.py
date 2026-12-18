"""Furniture records shared by the offline importer and read-only catalogue API."""

import json
import sqlite3
import unicodedata
from datetime import datetime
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
    primitive: Literal[
        "box",
        "sofa",
        "bed",
        "shelf",
        "table",
        "chair",
        "wardrobe",
        "desk",
        "lamp",
        "sectional",
        "tv",
        "cabinet",
        "drawers",
        "office",
        "counter",
        "island",
        "fridge",
        "washer",
        "toilet",
        "basin",
        "shower",
        "bathtub",
        "shoe",
        "armchair",
        "coffee",
        "pantry",
        "vanity",
        "stool",
        "beanbag",
        "bench",
        "tv_screen",
        "bookshelf",
        "rug",
        "plant",
        "pendant",
        "bunk",
        "crib",
        "dresser",
        "mirror",
        "piano",
        "appliance",
        "sink_cabinet",
        "towel_rack",
        "cat_tree",
        "pet_bed",
    ]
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
    brand: Text | None = None
    retailer: Text | None = None
    room_group: Text = "其他"
    category: Text
    style_tags: list[Text] = Field(max_length=20)
    width_mm: FurnitureLength
    depth_mm: FurnitureLength
    height_mm: FurnitureLength
    price: Annotated[int, Field(ge=0, le=100_000_000)] | None = None
    currency: Literal["TWD"]
    product_url: Link | None = None
    model: ParametricModel | AssetModel
    source: Text
    external_id: Text
    dims_verified: bool = False
    price_verified: bool = False
    updated_at: AwareDatetime

    @property
    def lift_mm(self) -> int:
        """Wall-hung pieces start above the floor; height_mm is the body, not the top edge."""
        lift = self.model.params.get("lift", 0) if isinstance(self.model, ParametricModel) else 0
        return int(lift) if type(lift) in (int, float) and 0 <= lift <= 20_000 else 0

    @field_validator("id")
    @classmethod
    def routable_id(cls, value: str) -> str:
        if value == "facets":
            raise ValueError("reserved catalog route")
        return value


SEED = Path(__file__).resolve().parents[1] / "fixtures" / "catalog.json"
LEGACY = SEED.with_name("legacy_catalog.json")


def _search_key(value: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", value.casefold()) if not unicodedata.combining(c))


# Sort the numbered menu numerically past 99. Imported, unnumbered slugs follow it.
_MENU_NUMBER = "CASE WHEN slug GLOB '[0-9]*-*' THEN CAST(slug AS INTEGER) ELSE 2147483647 END"
_MENU_ORDER = f"{_MENU_NUMBER}, slug"


class Catalog:
    def __init__(self, db: Database):
        self.db = db

    def seed(self):
        adapter = TypeAdapter(list[CatalogItem])
        legacy = adapter.validate_json(LEGACY.read_bytes())
        self.upsert(
            adapter.validate_json(SEED.read_bytes()) + legacy, seed=True, retire=[i.id for i in legacy]
        )

    def upsert(
        self, items: list[CatalogItem], *, seed=False, dry_run=False, retire: list[str] | None = None
    ) -> tuple[int, int]:
        """One transaction. Preserve placement IDs across changes to an upstream record."""
        inserted = updated = 0
        seen = set()
        with self.db.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            # A restart refreshes built-in rows only when the fixture is newer than the stored
            # copy, so imported corrections survive. Park their slugs first: the menu order may
            # have shifted and slugs are unique.
            stale = set()
            for item in items if seed else []:
                key = (item.source, item.external_id)
                old = c.execute(
                    "SELECT id, json_extract(item_json,'$.updatedAt') AS at FROM catalog"
                    " WHERE source=? AND external_id=?",
                    key,
                ).fetchone()
                if old and datetime.fromisoformat(old["at"]) < item.updated_at:
                    stale.add(key)
                    c.execute("UPDATE catalog SET slug=? WHERE id=?", ("~" + old["id"], old["id"]))
            for row, item in enumerate(items, 1):
                key = (item.source, item.external_id)
                if key in seen:
                    raise ValueError(f"row {row}: duplicate source and external_id")
                seen.add(key)
                existing = c.execute(
                    "SELECT id FROM catalog WHERE source=? AND external_id=?", key
                ).fetchone()
                if existing:
                    if seed and key not in stale:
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
                            item.brand or "",
                            item.retailer or "",
                            item.room_group,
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
            if retire:
                # Preserve imported metadata and all saved placements on upgrade.
                c.executemany(
                    "UPDATE catalog SET retired=1 WHERE id=? AND retired=0", [(id,) for id in retire]
                )
            c.execute("ROLLBACK" if dry_run else "COMMIT")
        return inserted, updated

    def get(self, item_id: str) -> CatalogItem | None:
        with self.db.conn() as c:
            row = c.execute("SELECT item_json FROM catalog WHERE id=?", (item_id,)).fetchone()
        return CatalogItem.model_validate_json(row[0]) if row else None

    def active_items(self, ids: set[str]) -> list[CatalogItem]:
        """Fetch the complete allowlist independently of browsing order and pagination."""
        with self.db.conn() as c:
            rows = c.execute(
                "SELECT item_json FROM catalog WHERE retired=0 AND id IN "
                "(SELECT value FROM json_each(?)) ORDER BY " + _MENU_ORDER,
                (json.dumps(sorted(ids)),),
            )
            return [CatalogItem.model_validate_json(row[0]) for row in rows]

    def contains_all(self, ids: set[str]) -> bool:
        with self.db.conn() as c:
            count = c.execute(
                "SELECT count(*) FROM catalog WHERE id IN (SELECT value FROM json_each(?))",
                (json.dumps(sorted(ids)),),
            ).fetchone()[0]
        return count == len(ids)

    def facets(self) -> tuple[list[str], list[str], dict[str, int]]:
        with self.db.conn() as c:
            styles = c.execute(
                "SELECT DISTINCT value FROM catalog,json_each(item_json,'$.styleTags') "
                "WHERE retired=0 ORDER BY 1"
            )
            categories = c.execute(
                "SELECT DISTINCT json_extract(item_json,'$.category') FROM catalog WHERE retired=0 ORDER BY 1"
            )
            groups = c.execute(
                "SELECT coalesce(json_extract(item_json,'$.roomGroup'),'其他') AS room, count(*) "
                "FROM catalog WHERE retired=0 GROUP BY room "
                f"ORDER BY min({_MENU_NUMBER}), min(slug)"
            )
            return (
                [row[0] for row in styles],
                [row[0] for row in categories],
                {row[0]: row[1] for row in groups},
            )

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
        room_group: str | None = None,
    ) -> tuple[list[CatalogItem], int]:
        clauses = ["retired=0"]
        args = []
        for clause, value in [
            ("? IN (SELECT value FROM json_each(item_json,'$.styleTags'))", style),
            ("json_extract(item_json,'$.category')=?", category),
            ("coalesce(json_extract(item_json,'$.roomGroup'),'其他')=?", room_group),
            ("instr(search_text,?)>0", _search_key(q.strip()) if q else None),
            ("json_extract(item_json,'$.price')>=?", min_price),
            ("json_extract(item_json,'$.price')<=?", max_price),
        ]:
            if value is not None:
                clauses.append(clause)
                args.append(value)
        where = " WHERE " + " AND ".join(clauses)
        with self.db.conn() as c:
            c.execute("BEGIN")
            total = c.execute("SELECT count(*) FROM catalog" + where, args).fetchone()[0]
            rows = c.execute(
                "SELECT item_json FROM catalog" + where + " ORDER BY " + _MENU_ORDER + " LIMIT ? OFFSET ?",
                [*args, limit, offset],
            ).fetchall()
        return [CatalogItem.model_validate_json(row[0]) for row in rows], total
