"""`RawExtraction` — what a vision model must report, in normalised-image pixels.

The model reports *observations only*: wall centrelines, opening jambs, label
anchors and dimension strings verbatim. All metric conversion happens in
deterministic code (:mod:`app.plan.postprocess`).

Model output is untrusted (prompt injection via text printed on an uploaded
plan): unknown keys are ignored, numbers are range-checked, and every text
field is sanitised and length-capped (:mod:`app.security.sanitize`).
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from ..security.sanitize import SafeName, SafeText

Coord = Annotated[float, Field(ge=-100_000, le=100_000)]


class _M(BaseModel):
    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)


class XY(_M):
    x: Coord
    y: Coord

    def t(self) -> tuple[float, float]:
        return (self.x, self.y)


class RawBox(_M):
    x: Coord
    y: Coord
    width: Annotated[float, Field(gt=0, le=20000)]
    height: Annotated[float, Field(gt=0, le=20000)]


class RawUnit(_M):
    label: Annotated[SafeName(40), Field(min_length=1, max_length=40)]
    bbox: RawBox


class RawWall(_M):
    style: Literal["solid", "dashed"] = "solid"
    a: XY
    b: XY
    thickness_px: Annotated[float, Field(gt=0, le=1000)]
    kind: Literal["exterior", "interior", "partition"] = "interior"


class RawOpening(_M):
    type: Literal["door", "sliding_door", "window", "opening"]
    a: XY
    """One jamb, on the host wall's centreline."""
    b: XY
    """The other jamb."""
    hinge_at: XY | None = None
    """Door only: the jamb the leaf is hinged on."""
    swing_toward: XY | None = None
    """Door only: any point inside the room the leaf swings into."""
    label: Annotated[SafeText(40), Field(max_length=40)] | None = None


class RawRoom(_M):
    name: Annotated[SafeName(40), Field(min_length=1, max_length=40)]
    """Room label verbatim, e.g. 主臥室, 客廳, 衛浴."""
    label_at: XY
    area_ping: Annotated[float, Field(ge=0, le=10_000)] | None = None


class RawDimension(_M):
    text: Annotated[SafeName(40), Field(min_length=1, max_length=40)]
    """Dimension string verbatim, e.g. "3,600", "360", "3.6M"."""
    a: XY
    """Extension-line endpoint (tick) at one end of the measured span."""
    b: XY


class RawColumn(_M):
    polygon: Annotated[list[XY], Field(min_length=3, max_length=64)]


class RawFurniture(_M):
    kind: SafeText(80)
    label: SafeText(120) | None = None
    center: XY
    width_px: float | None = None
    depth_px: float | None = None
    rotation_deg: float = 0.0
    confidence: float = 0.7


class RawExtraction(_M):
    furniture: list[RawFurniture] = Field(default_factory=list, max_length=300)
    area_labels: list[Annotated[SafeName(80), Field(min_length=1, max_length=80)]] = Field(
        default_factory=list, max_length=20
    )
    unit_candidates: list[RawUnit] = Field(default_factory=list, max_length=30)
    units_hint: Literal["mm", "cm", "unknown"] = "unknown"
    walls: Annotated[list[RawWall], Field(max_length=1000)] = Field(default_factory=list)
    openings: Annotated[list[RawOpening], Field(max_length=500)] = Field(default_factory=list)
    rooms: Annotated[list[RawRoom], Field(max_length=200)] = Field(default_factory=list)
    dimensions: Annotated[list[RawDimension], Field(max_length=300)] = Field(default_factory=list)
    columns: Annotated[list[RawColumn], Field(max_length=200)] = Field(default_factory=list)
    notes: Annotated[SafeText(2000), Field(max_length=2000)] | None = None


def bounds_errors(raw: RawExtraction, width: int, height: int) -> list[str]:
    """Coordinates must lie on the image (2 % slack). Returned as repair hints."""
    sx, sy = width * 0.02, height * 0.02
    errors: list[str] = []

    def check(where: str, p: XY) -> None:
        if not (-sx <= p.x <= width + sx and -sy <= p.y <= height + sy):
            errors.append(f"{where}: point ({p.x:.0f},{p.y:.0f}) is outside the {width}x{height} image")

    for u in raw.unit_candidates:
        b = u.bbox
        if b.x < 0 or b.y < 0 or b.x + b.width > width or b.y + b.height > height:
            errors.append("unit candidate must lie inside the image")
    for i, w in enumerate(raw.walls):
        check(f"walls[{i}].a", w.a)
        check(f"walls[{i}].b", w.b)
    for i, o in enumerate(raw.openings):
        check(f"openings[{i}].a", o.a)
        check(f"openings[{i}].b", o.b)
        if o.hinge_at:
            check(f"openings[{i}].hinge_at", o.hinge_at)
        if o.swing_toward:
            check(f"openings[{i}].swing_toward", o.swing_toward)
    for i, col in enumerate(raw.columns):
        for pt in col.polygon:
            check(f"columns[{i}]", pt)
    for i, f in enumerate(raw.furniture):
        check(f"furniture[{i}].center", f.center)
    for i, r in enumerate(raw.rooms):
        check(f"rooms[{i}].label_at", r.label_at)
    for i, d in enumerate(raw.dimensions):
        check(f"dimensions[{i}].a", d.a)
        check(f"dimensions[{i}].b", d.b)
    return errors[:20]


def translate(raw: RawExtraction, x: int, y: int) -> RawExtraction:
    """Register crop-local observations back to the original image. Cache stays local."""
    result = raw.model_copy(deep=True)
    points = [p for w in [*result.walls, *result.dimensions] for p in (w.a, w.b)]
    points.extend(p for o in result.openings for p in (o.a, o.b, o.hinge_at, o.swing_toward) if p)
    points.extend(f.center for f in result.furniture)
    points.extend(r.label_at for r in result.rooms)
    points.extend(p for c in result.columns for p in c.polygon)
    for p in points:
        p.x += x
        p.y += y
    for u in result.unit_candidates:
        u.bbox.x += x
        u.bbox.y += y
    return result
