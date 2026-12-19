"""Structured reconstruction geometry (mm) → editable homebody.plan/1 draft.

Reuses the scan/extraction post-processing (rectify, split, host openings,
bounded-face rooms) so photo reconstructions behave exactly like scans in the
editor. Every wall gets a confidence ≤ 0.6 and the plan carries
``RECONSTRUCTION_APPROXIMATE`` plus the provider's accuracy self-report.
"""

from __future__ import annotations

from collections import defaultdict
from statistics import median

from ..plan import schema as s
from ..plan.furniture_match import FurnitureObservation, place_observed_furniture
from ..plan.geometry import P, add, dist, dot, is_simple_polygon, scale, signed_area, sub
from ..plan.postprocess import build_walls, derive_rooms, finish_openings, host_opening, mm_pt
from ..plan.rectify import FinalWall, WorkWall
from ..vision.raw import XY, RawRoom
from .base import GWall, RoomGeometry

MAX_WALL_CONFIDENCE = 0.6
LOW_CONFIDENCE = 0.5


def _rect_walls(width: float, depth: float, height: float | None) -> list[GWall]:
    pts = [(0, 0), (width, 0), (width, depth), (0, depth)]
    return [
        GWall.model_validate(
            {
                "a": {"x": a[0], "y": a[1]},
                "b": {"x": b[0], "y": b[1]},
                "thicknessMm": 120,
                "heightMm": height,
                "confidence": 0.3,
            }
        )
        for a, b in zip(pts, pts[1:] + pts[:1], strict=True)
    ]


def _distance_sq(p: P, w: WorkWall) -> float:
    d = sub(w.b, w.a)
    t = dot(sub(p, w.a), d) / max(dot(d, d), 1e-9)
    diff = sub(p, add(w.a, scale(d, max(0.0, min(1.0, t)))))
    return dot(diff, diff)


def _closing_wall(walls: list[FinalWall]) -> FinalWall | None:
    """Walk the rectified chain, rejecting branches, disconnected cycles and crossings."""
    if not 3 <= len(walls) < s.MAX_WALLS:
        return None
    neighbors = defaultdict(list)
    for wall in walls:
        neighbors[wall.a].append(wall.b)
        neighbors[wall.b].append(wall.a)
    ends = [p for p, adjacent in neighbors.items() if len(adjacent) == 1]
    if len(ends) != 2 or any(len(adjacent) > 2 for adjacent in neighbors.values()):
        return None
    path = [ends[0]]
    while path[-1] != ends[1]:
        path.append(next(p for p in neighbors[path[-1]] if len(path) == 1 or p != path[-2]))
    if (
        len(path) != len(walls) + 1
        or dist(*ends) < 100
        or not signed_area(path)
        or not is_simple_polygon(path)
    ):
        return None
    return FinalWall(f"w{len(walls) + 1}", *ends, round(median(w.thickness for w in walls)), "interior")


def geometry_to_plan(
    geo: RoomGeometry,
    current: s.PlanV1,
    now: str,
    info: s.ReconstructionInfo,
    *,
    demo: bool = False,
) -> s.PlanV1:
    warnings: list[s.PlanWarning] = []

    def warn(code, message, refs=None):
        warnings.append(s.PlanWarning(code=code, message=message[:500], refs=refs or []))

    warn(
        "RECONSTRUCTION_APPROXIMATE",
        "此平面由照片／影片推估，尺寸可能有誤差"
        + (f"（模型自估約 ±{info.estimated_error_mm} mm）" if info.estimated_error_mm is not None else "")
        + "，請以捲尺核對主要牆長與門窗位置。",
    )
    if demo:
        warn("DEMO_RESULT", "示範模式：此結果為固定的範例房間，並非依照您上傳的影像重建。")
    if geo.overall_confidence < LOW_CONFIDENCE:
        warn("LOW_CONFIDENCE", f"重建信心偏低（{geo.overall_confidence:.2f}），建議補拍牆角與門窗後重試。")
    for note in geo.warnings:
        if "示範模式" not in note:
            warn("RECONSTRUCTION_NOTE", note)

    gwalls = list(geo.walls)
    if not gwalls:
        sized = [r for r in geo.rooms if r.width_mm and r.depth_mm]
        if sized:
            r = sized[0]
            gwalls = _rect_walls(r.width_mm + 120, r.depth_mm + 120, r.height_mm)  # type: ignore[operator]
            warn("RECONSTRUCTION_NOTE", f"未取得牆線，已依「{r.name}」的長寬建立矩形房間。")
    if not gwalls:
        raise ValueError("reconstruction returned no walls or room dimensions")

    pts = [p for w in gwalls for p in (w.a, w.b)]
    ox, oy = min(p.x for p in pts), min(p.y for p in pts)

    def mm(p, factor: float = 1) -> P:
        return (p.x * factor - ox, p.y * factor - oy)

    if any(w.thickness_mm is None or not 50 <= w.thickness_mm <= 600 for w in gwalls):
        warn("WALL_THICKNESS_ASSUMED", "部分牆厚無法判斷，以 120 mm 估算，請現場確認。")
    work = [
        WorkWall(
            mm(w.a),
            mm(w.b),
            w.thickness_mm if w.thickness_mm and 50 <= w.thickness_mm <= 600 else 120,
            "interior",
        )
        for w in gwalls
    ]
    observations = [(o, mm(o.a), mm(o.b)) for o in geo.openings]
    final, walls = build_walls(work, [(a, b) for _, a, b in observations], warn)
    if not walls or len(walls) > s.MAX_WALLS:
        raise ValueError("no usable walls")

    heights = [w.height_mm for w in gwalls if w.height_mm]
    default_h = round(median(heights)) if heights else current.defaults.wall_height
    default_h = max(1500, min(6000, default_h))
    for w, f in zip(walls, final, strict=True):
        mid = scale(add(f.a, f.b), 0.5)
        i = min(range(len(work)), key=lambda k: _distance_sq(mid, work[k]))
        h = gwalls[i].height_mm
        w.height = max(1500, min(6000, round(h))) if h else None
        w.confidence = round(min(MAX_WALL_CONFIDENCE, gwalls[i].confidence or LOW_CONFIDENCE), 2)

    closing = _closing_wall(final)
    if closing:
        final.append(closing)
        walls.append(
            s.Wall(
                id=closing.id,
                a=mm_pt(closing.a),
                b=mm_pt(closing.b),
                thickness=closing.thickness,
                kind="interior",
                height=default_h,
                confidence=0.3,
                needs_review=True,
            )
        )
        warn(
            "RECONSTRUCTION_NOTE",
            "單張照片未拍到鏡頭後方牆面，已自動補齊第四面推估牆以建立完整空間，可於平面校正微調深度。",
        )

    placed, unplaced = [], []
    order = {w.id: i for i, w in enumerate(final)}
    for o, a, b in observations:
        is_window = o.type == "window"
        height = round(o.height_mm) if o.height_mm else (1400 if is_window else current.defaults.door_height)
        sill = round(o.sill_mm) if o.sill_mm is not None else (900 if is_window else 0)
        assumed = [f for f, v in (("height", o.height_mm), ("sill", o.sill_mm)) if v is None]
        if o.type == "door":
            assumed.append("swing")
        host = host_opening(final, a, b)
        if not host:
            unplaced.append(s.ScanOpening(type=o.type, a=mm_pt(a), b=mm_pt(b), height=height, sill=sill))
            continue
        wall, offset, end = host
        placed.append(
            (
                order[wall.id],
                offset,
                s.Opening(
                    id="tmp",
                    wall_id=wall.id,
                    type=o.type,
                    offset=offset,
                    width=end - offset,
                    height=height,
                    sill=sill,
                    assumed=assumed,
                    confidence=round(min(MAX_WALL_CONFIDENCE, o.confidence or LOW_CONFIDENCE), 2),
                ),
            )
        )
    openings = finish_openings(placed, len(unplaced), warn)

    labels = []
    for r in geo.rooms:
        if r.label_at is not None:
            at = mm(r.label_at)
            labels.append((RawRoom(name=r.name, label_at=XY(x=at[0], y=at[1])), at))
    rooms = derive_rooms(final, labels, warn)
    room_heights = {r.name: r.height_mm for r in geo.rooms if r.height_mm}
    for room in rooms:
        h = room_heights.get(room.name)
        if h and 1500 <= h <= 6000:
            room.ceiling_height = round(h)

    plan = s.PlanV1(
        id=current.id,
        name=current.name,
        meta=s.Meta(created_at=current.meta.created_at, updated_at=now),
        defaults=s.Defaults(
            wall_height=default_h,
            ceiling_height=min(default_h, current.defaults.ceiling_height) if not heights else default_h,
            door_height=current.defaults.door_height,
        ),
        walls=[s.Wall.model_validate(w.model_dump()) for w in walls],
        openings=openings,
        rooms=rooms,
        furniture=place_observed_furniture(
            (
                FurnitureObservation(
                    f.kind,
                    *mm(f, 1000),
                    label=f.label,
                    width_mm=f.width_mm,
                    depth_mm=f.depth_mm,
                    rotation_deg=f.rotation_deg,
                    confidence=f.confidence,
                )
                for f in geo.furniture
            ),
            existing_ids=(f.id for f in current.furniture or []),
        )
        or None,
        scan=s.ScanInfo(
            format=info.input,
            approximate=True,
            warnings=warnings[: s.MAX_WARNINGS],
            unplaced_openings=unplaced,
        ),
        reconstruction=info,
    )
    return s.PlanV1.model_validate(plan.model_dump(by_alias=True))
