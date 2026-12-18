"""`homebody.plan/1.1` — the persisted geometry document (units: integer millimetres).

These Pydantic models are the single source of truth. `scripts/export_schema.py`
emits JSON Schema (``shared/plan.v1.schema.json``) and TypeScript types
(``frontend/src/lib/plan/types.gen.ts``) from them.

Conventions (see docs/MVP_PLAN.md §2):
- Plan coordinates: +x right, +y down (same orientation as the source image).
- For wall ``a→b``, ``left``/``right`` are as seen walking from a to b in plan view
  (y-down). Numerically: point p is on the *left* when
  ``cross(b - a, p - a) < 0``.
- Room polygons are clear (inside-face) polygons, clockwise on screen, i.e. a
  positive shoelace area in y-down coordinates.

Validation here is *structural* (enforced on every save). Geometric
output-eligibility checks live in :mod:`app.plan.validate`.
"""

from __future__ import annotations

import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel

SCHEMA_ID = "homebody.plan/1.1"

MAX_COORD = 1_000_000  # 1 km: generous bound, keeps numbers finite and sane
MAX_WALLS = 2000
MAX_OPENINGS = 1000
MAX_ROOMS = 300
MAX_COLUMNS = 300
MAX_ANNOTATIONS = 500
MAX_WARNINGS = 500

Mm = Annotated[int, Field(ge=-MAX_COORD, le=MAX_COORD)]
Id = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")]
Confidence = Annotated[float, Field(ge=0.0, le=1.0)]
Height = Annotated[int, Field(ge=500, le=20_000)]


class Model(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
        allow_inf_nan=False,
        serialize_by_alias=True,
        use_attribute_docstrings=True,
    )


class Pt(Model):
    x: Mm
    y: Mm


class PxPoint(Model):
    """A point in normalised-image pixel coordinates (may be fractional)."""

    x: Annotated[float, Field(ge=-100_000, le=100_000)]
    y: Annotated[float, Field(ge=-100_000, le=100_000)]


class Defaults(Model):
    wall_height: Height = 3000
    ceiling_height: Height = 2800
    door_height: Height = 2100


class Transform(Model):
    """``plan_mm = (px - originPx) * mmPerPx``. Rotation is not supported in v1."""

    mm_per_px: Annotated[float, Field(gt=0, le=10_000)]
    origin_px: PxPoint


ScaleMethod = Literal["dimension_text", "user_calibration", "user_area", "assumed"]


class Crop(Model):
    """Rectangle on the original normalised PNG, in pixels."""

    x: Annotated[int, Field(strict=True, ge=0, le=20000)]
    y: Annotated[int, Field(strict=True, ge=0, le=20000)]
    width: Annotated[int, Field(strict=True, ge=1, le=20000)]
    height: Annotated[int, Field(strict=True, ge=1, le=20000)]


class UnitCandidate(Model):
    label: Annotated[str, Field(min_length=1, max_length=40)]
    bbox: Crop


class ScaleSuggestion(Model):
    label: Annotated[str, Field(max_length=100)]
    area_m2: Annotated[float, Field(gt=0)]
    room_ids: list[Id] = Field(default_factory=list, max_length=MAX_ROOMS)
    """Empty for whole-unit areas. Otherwise use only these labelled rooms."""
    mm_per_px: Annotated[float, Field(gt=0)]
    implied_interior_m2: Annotated[float, Field(gt=0)]


class Source(Model):
    crop: Crop | None = None
    image_id: Id
    width_px: Annotated[int, Field(ge=1, le=20_000)]
    height_px: Annotated[int, Field(ge=1, le=20_000)]
    transform: Transform
    scale_method: ScaleMethod
    scale_confidence: Confidence


WallKind = Literal["exterior", "interior", "partition"]


class Wall(Model):
    id: Id
    a: Pt
    b: Pt
    """Centreline endpoints."""
    thickness: Annotated[int, Field(ge=50, le=600)]
    height: Height | None = None
    """Defaults to ``defaults.wallHeight``."""
    kind: WallKind
    style: Literal["solid", "dashed"] | None = None
    needs_review: bool | None = None
    confidence: Confidence | None = None

    @model_validator(mode="after")
    def _min_length(self) -> Wall:
        if math.hypot(self.b.x - self.a.x, self.b.y - self.a.y) < 100:
            raise ValueError(f"wall {self.id} is shorter than 100 mm")
        return self

    @property
    def length(self) -> float:
        return math.hypot(self.b.x - self.a.x, self.b.y - self.a.y)


OpeningType = Literal["door", "sliding_door", "window", "opening"]
Side = Literal["left", "right"]
AssumedField = Literal["height", "sill", "swing", "width"]


class Swing(Model):
    hinge: Literal["a", "b"]
    """Which jamb carries the hinge: the one nearer wall.a or wall.b."""
    side: Side
    """Which wall side the leaf opens toward."""


class Opening(Model):
    id: Id
    wall_id: Id
    type: OpeningType
    offset: Annotated[int, Field(ge=0, le=MAX_COORD)]
    """Distance from wall.a along a→b to the opening's near jamb."""
    width: Annotated[int, Field(gt=0, le=20_000)]
    height: Annotated[int, Field(gt=0, le=20_000)]
    sill: Annotated[int, Field(ge=0, le=20_000)]
    swing: Swing | None = None
    """Omitted when unknown — never guessed."""
    label: Annotated[str, Field(max_length=40)] | None = None
    assumed: list[AssumedField] = Field(default_factory=list, max_length=4)
    """Values that were defaulted rather than observed or user-confirmed."""
    confidence: Confidence | None = None


RoomType = Literal[
    "living",
    "dining",
    "kitchen",
    "bedroom",
    "master_bedroom",
    "bathroom",
    "balcony",
    "entrance",
    "study",
    "storage",
    "utility",
    "corridor",
    "other",
]


class RoomEdge(Model):
    wall_id: Id
    side: Side
    """The side of the wall that faces into this room."""


class RoomFinishes(Model):
    ceiling: Literal["flat", "indirect_light", "curved", "wood_slat", "exposed"] | None = None
    floor: Literal["wood_light", "herringbone", "wood_walnut", "tile_beige", "terrazzo"] | None = None
    wall: (
        Literal["paint_cream", "paint_white", "slat_wood", "stone_slab", "system_cabinet", "sage_accent"]
        | None
    ) = None


class Room(Model):
    finishes: RoomFinishes | None = None
    id: Id
    name: Annotated[str, Field(min_length=1, max_length=40)]
    type: RoomType
    polygon: Annotated[list[Pt], Field(min_length=3, max_length=400)]
    """Clear (inside-face) polygon, clockwise on screen; first point not repeated."""
    edges: Annotated[list[RoomEdge | None], Field(max_length=400)] = Field(default_factory=list)
    """``edges[i]`` describes ``polygon[i] → polygon[(i+1) % n]``; null for short jogs."""
    ceiling_height: Height | None = None
    label_at: Pt | None = None
    area_ping: Annotated[float, Field(ge=0, le=10_000)] | None = None
    """坪 as printed on the plan (1 坪 = 3.305785 m²)."""
    confidence: Confidence | None = None

    @model_validator(mode="after")
    def _edges_match(self) -> Room:
        if self.edges and len(self.edges) != len(self.polygon):
            raise ValueError(f"room {self.id}: edges must have one entry per polygon edge")
        return self


class Column(Model):
    id: Id
    polygon: Annotated[list[Pt], Field(min_length=3, max_length=64)]
    confidence: Confidence | None = None


class DimensionAnnotation(Model):
    text: Annotated[str, Field(max_length=40)]
    """Raw text as read, e.g. ``3,600`` or ``360cm``."""
    value_mm: Annotated[int, Field(ge=0, le=MAX_COORD)]
    a: Pt
    b: Pt
    axis: Literal["h", "v", "other"]
    used_for_scale: bool
    residual_pct: Annotated[float, Field(ge=-1e6, le=1e6)] | None = None
    """(printed − measured) / printed × 100 under the final scale."""


WarningCode = Literal[
    "AREA_SCALE_APPLIED",
    "AREA_SCALE_NO_ROOMS",
    "AREA_SCALE_OUT_OF_RANGE",
    "MULTI_UNIT",
    "DASHED_PARTITIONS_REVIEW",
    "ROOM_NOT_SPLIT",
    "SCAN_APPROXIMATE",
    "WALL_THICKNESS_ASSUMED",
    "SCALE_ASSUMED",
    "SCALE_INCONSISTENT",
    "SCALE_SINGLE_AXIS",
    "UNITS_AMBIGUOUS",
    "OPENING_UNATTACHED",
    "OPENING_OVERLAP",
    "WALL_TOO_SHORT",
    "ANGLED_WALL",
    "DANGLING_WALL",
    "UNLABELED_ROOM",
    "ORPHAN_LABEL",
    "COLLAPSED_ROOM",
    "AREA_MISMATCH",
    "COLUMN_NOT_MODELED",
    "NO_ROOMS",
    "OUT_OF_IMAGE",
    "RECONSTRUCTION_APPROXIMATE",
    "RECONSTRUCTION_NOTE",
    "LOW_CONFIDENCE",
    "DEMO_RESULT",
    "MODEL_DIMENSION_MISMATCH",
]


class PlanWarning(Model):
    code: WarningCode
    message: Annotated[str, Field(max_length=500)]
    """zh-TW, shown in the UI."""
    refs: list[Id] = Field(default_factory=list, max_length=50)


class UnplacedOpening(Model):
    type: OpeningType
    a_px: PxPoint
    b_px: PxPoint
    label: Annotated[str, Field(max_length=40)] | None = None


class Extraction(Model):
    provider: Literal["anthropic", "openai", "gemini", "mock"]
    model: Annotated[str, Field(max_length=100)]
    at: Annotated[str, Field(max_length=40)]
    image_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    prompt_version: Annotated[str, Field(max_length=40)]
    needs_calibration: bool
    """Metric output requires explicit confirmation, even with printed dimensions."""
    area_labels: list[Annotated[str, Field(max_length=80)]] | None = Field(default=None, max_length=20)
    scale_suggestion: ScaleSuggestion | None = None
    unit_candidates: list[UnitCandidate] | None = Field(default=None, max_length=30)
    warnings: Annotated[list[PlanWarning], Field(max_length=MAX_WARNINGS)] = Field(default_factory=list)
    unplaced_openings: Annotated[list[UnplacedOpening], Field(max_length=MAX_OPENINGS)] = Field(
        default_factory=list
    )


class ScanOpening(Model):
    type: OpeningType
    a: Pt
    b: Pt
    height: Annotated[int, Field(gt=0, le=20_000)]
    sill: Annotated[int, Field(ge=0, le=20_000)]


class ScanInfo(Model):
    format: Literal["roomplan", "usdz", "glb", "obj", "photos", "video"]
    approximate: bool
    warnings: list[PlanWarning] = Field(default_factory=list, max_length=MAX_WARNINGS)
    unplaced_openings: list[ScanOpening] = Field(default_factory=list, max_length=MAX_OPENINGS)


AssetKind = Literal["glb", "blend", "blender_script", "geometry_json"]


class AssetRef(Model):
    id: Id
    kind: AssetKind
    size_bytes: Annotated[int, Field(ge=0)]


class ReconstructionInfo(Model):
    """Provenance and accuracy of a photo/video → 3D reconstruction (§12, owner addition A)."""

    job_id: Id
    input: Literal["photos", "video"]
    provider: Annotated[str, Field(max_length=40)]
    model: Annotated[str, Field(max_length=100)]
    at: Annotated[str, Field(max_length=40)]
    frame_count: Annotated[int, Field(ge=1, le=64)]
    confidence: Confidence
    """The model's self-reported overall confidence (not a measured accuracy)."""
    estimated_error_mm: Annotated[int, Field(ge=0, le=10_000)] | None = None
    """The model's estimate of typical dimension error; verify on site."""
    scale_reference: Annotated[str, Field(max_length=200)] | None = None
    """What the metric scale was inferred from, e.g. "door height 2100 mm (assumed)"."""
    blender: Literal["executed", "stored", "failed", "none"]
    """Whether the model's Blender script was run (BLENDER_BIN), only stored, failed, or absent."""
    assets: Annotated[list[AssetRef], Field(max_length=10)] = Field(default_factory=list)


FurnitureLength = Annotated[int, Field(gt=0, le=20_000)]


class FurnitureSize(Model):
    w: FurnitureLength
    d: FurnitureLength
    h: FurnitureLength


class FurnitureInstance(Model):
    id: Id
    catalog_id: Id
    at: Pt
    """Footprint centre in plan mm."""
    rotation: Annotated[float, Field(ge=-360, le=360)]
    """Clockwise degrees from back facing -y. Editor snaps to 15 degrees."""
    size: FurnitureSize
    """Editable millimetre snapshot, independent of later catalogue updates."""
    elevation: Annotated[int, Field(ge=0, le=20_000)] = 0
    label: Annotated[str, Field(max_length=120)] | None = None
    color: Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$")] | None = None
    material: (
        Literal["fabric", "leather", "wood_light", "wood_walnut", "stone", "matte_lacquer", "metal", "glass"]
        | None
    ) = None


class Meta(Model):
    created_at: Annotated[str, Field(max_length=40)]
    updated_at: Annotated[str, Field(max_length=40)]


class PlanV1(Model):
    schema_: Literal["homebody.plan/1", "homebody.plan/1.1"] = Field(default=SCHEMA_ID, alias="schema")
    id: Id
    name: Annotated[str, Field(max_length=100)]
    units: Literal["mm"] = "mm"
    defaults: Defaults = Field(default_factory=Defaults)
    source: Source | None = None
    scale_confirmation: Literal["user_calibration", "user_area"] | None = None
    """Confirmation for plans without a source image, such as scans."""
    walls: Annotated[list[Wall], Field(max_length=MAX_WALLS)] = Field(default_factory=list)
    openings: Annotated[list[Opening], Field(max_length=MAX_OPENINGS)] = Field(default_factory=list)
    rooms: Annotated[list[Room], Field(max_length=MAX_ROOMS)] = Field(default_factory=list)
    columns: Annotated[list[Column], Field(max_length=MAX_COLUMNS)] = Field(default_factory=list)
    annotations: Annotated[list[DimensionAnnotation], Field(max_length=MAX_ANNOTATIONS)] = Field(
        default_factory=list
    )
    extraction: Extraction | None = None
    scan: ScanInfo | None = None
    reconstruction: ReconstructionInfo | None = None
    furniture: Annotated[list[FurnitureInstance], Field(max_length=1000)] | None = None
    meta: Meta

    @model_validator(mode="after")
    def _ids_and_refs(self) -> PlanV1:
        if self.source:
            boxes = [u.bbox for u in self.extraction.unit_candidates or []] if self.extraction else []
            if self.source.crop:
                boxes.append(self.source.crop)
            for box in boxes:
                if box.x + box.width > self.source.width_px or box.y + box.height > self.source.height_px:
                    raise ValueError("crop outside image")
        # Simplicity checks are quadratic per polygon. Bound the aggregate work too.
        if sum(len(r.polygon) ** 2 for r in self.rooms) > 1_000_000:
            raise ValueError("room boundaries too complex")
        seen: set[str] = set()
        for group in (self.walls, self.openings, self.rooms, self.columns, self.furniture or []):
            for item in group:
                if item.id in seen:
                    raise ValueError(f"duplicate id {item.id!r}")
                seen.add(item.id)
        wall_ids = {w.id for w in self.walls}
        for o in self.openings:
            if o.wall_id not in wall_ids:
                raise ValueError(f"opening {o.id} references unknown wall {o.wall_id!r}")
        for r in self.rooms:
            for e in r.edges:
                if e is not None and e.wall_id not in wall_ids:
                    raise ValueError(f"room {r.id} references unknown wall {e.wall_id!r}")
        return self

    def to_json(self) -> str:
        return self.model_dump_json(by_alias=True, exclude_none=True)


def empty_plan(plan_id: str, name: str, now: str) -> PlanV1:
    return PlanV1(id=plan_id, name=name, meta=Meta(created_at=now, updated_at=now))
