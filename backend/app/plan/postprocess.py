"""RawExtraction (pixels) → PlanV1 draft (millimetres) + warnings.

Pure and deterministic. Steps (docs/MVP_PLAN.md §3.2):
scale → px→mm with a fixed origin → rectify walls → host openings →
bounded-face rooms + labels → annotations → validate.
"""

from __future__ import annotations

import itertools
import math
import statistics
from collections.abc import Callable
from dataclasses import dataclass

from ..vision.raw import RawExtraction, RawRoom
from . import schema as s
from .footprint import complete
from .furniture_match import FurnitureObservation, infer_rooms, place_observed_furniture
from .geometry import P, cross, dot, point_in_polygon, signed_area, sub, unit
from .rectify import FinalWall, RectifyResult, WorkWall, rectify
from .review import PING_M2, area_m2, is_interior, suggest_scale, unit_candidates
from .rooms import GraphWall, find_faces, structural_box
from .roomtypes import room_type_for
from .scale import estimate_scale

OPENING_MAX_ANGLE_DEG = 10.0
OPENING_END_TOL_MM = 50.0
AREA_MISMATCH_TOL = 0.2


@dataclass(frozen=True)
class AreaTarget:
    ping: float
    title_ping: float | None = None
    ratio: float | None = None

    @property
    def m2(self) -> float:
        return self.ping * PING_M2

    def note(self) -> str:
        if self.title_ping is None:
            basis = f"輸入室內 {self.ping:g} 坪（{round(self.m2, 1):g} m²）"
        else:
            basis = (
                f"權狀 {self.title_ping:g} 坪、公設比 {self.ratio:g}%（室內約 {round(self.ping, 1):g} 坪）"
            )
        return (
            f"已依{basis}自動換算比例尺（以辨識出的全部封閉空間含陽台計算）。"
            "如需微調，可在平面校正以已知長度校正。"
        )


@dataclass
class Calibration:
    a: tuple[float, float]
    b: tuple[float, float]
    length_mm: float


@dataclass
class PostprocessResult:
    plan: s.PlanV1
    origin_px: tuple[float, float]


def _round10(v: float) -> int:
    return round(v / 10.0) * 10


def _opening_defaults(o_type: str, label: str | None, defaults: s.Defaults) -> tuple[int, int]:
    """(height, sill) — always recorded as assumed."""
    if o_type == "window":
        if label and "落地" in label:
            return defaults.door_height, 0
        return 1400, 900
    return defaults.door_height, 0


def _side_of(wall: FinalWall, p: P) -> str:
    d = sub(wall.b, wall.a)
    return "left" if cross(d, sub(p, wall.a)) < 0 else "right"


def host_opening(walls: list[FinalWall], ja: P, jb: P) -> tuple[FinalWall, int, int] | None:
    """Both jambs onto the same finite wall. Returns (wall, t_lo, t_hi)."""
    od = sub(jb, ja)
    if math.hypot(*od) < 1:
        return None
    od_u = unit(od)
    sin_max = math.sin(math.radians(OPENING_MAX_ANGLE_DEG))
    best: tuple[float, FinalWall, float, float] | None = None
    for w in walls:
        wd = sub(w.b, w.a)
        wl = math.hypot(*wd)
        du = (wd[0] / wl, wd[1] / wl)
        if abs(cross(du, od_u)) > sin_max:
            continue
        ta, tb = dot(sub(ja, w.a), du), dot(sub(jb, w.a), du)
        pa, pb = abs(cross(du, sub(ja, w.a))), abs(cross(du, sub(jb, w.a)))
        lim = w.thickness / 2 + 100
        if pa > lim or pb > lim:
            continue
        lo, hi = min(ta, tb), max(ta, tb)
        if lo < -OPENING_END_TOL_MM or hi > wl + OPENING_END_TOL_MM:
            continue
        score = pa + pb
        if best is None or score < best[0]:
            best = (score, w, max(0.0, lo), min(wl, hi))
    if best is None:
        return None
    _, wall, lo, hi = best
    offset = _round10(lo)
    end = min(_round10(hi), math.floor(math.dist(wall.a, wall.b)))
    return (wall, offset, end) if end > offset else None


Warn = Callable[..., None]


def mm_pt(p: P) -> s.Pt:
    return s.Pt(x=round(p[0]), y=round(p[1]))


def build_walls(
    work: list[WorkWall], openings_mm: list[tuple[P, P]], warn: Warn
) -> tuple[list[FinalWall], list[s.Wall]]:
    return _materialize(rectify(work, openings_mm), warn)


def _materialize(rect: RectifyResult, warn: Warn) -> tuple[list[FinalWall], list[s.Wall]]:
    if len(rect.walls) > s.MAX_WALLS:
        raise ValueError("too many wall segments")
    if rect.short_dropped:
        warn("WALL_TOO_SHORT", f"已忽略 {rect.short_dropped} 段過短（< 100 mm）的牆。")
    if rect.angled:
        warn(
            "ANGLED_WALL",
            "偵測到斜牆；試行版僅支援正交平面，斜牆的立面與尺寸請特別確認。",
            rect.angled[:50],
        )
    walls = [
        s.Wall(
            id=w.id,
            a=s.Pt(x=w.a[0], y=w.a[1]),
            b=s.Pt(x=w.b[0], y=w.b[1]),
            thickness=w.thickness,
            style="dashed" if w.dashed else None,
            needs_review=True if w.dashed else None,
            kind=w.kind,  # type: ignore[arg-type]
        )
        for w in rect.walls
    ]
    return rect.walls, walls


def finish_openings(
    placed: list[tuple[int, int, s.Opening]], unplaced_count: int, warn: Warn
) -> list[s.Opening]:
    placed.sort(key=lambda t: (t[0], t[1]))
    openings: list[s.Opening] = []
    for i, (_, _, o) in enumerate(placed):
        openings.append(o.model_copy(update={"id": f"o{i + 1}"}))
    if unplaced_count:
        warn(
            "OPENING_UNATTACHED",
            f"有 {unplaced_count} 個門窗無法對應到牆上，請手動指定所在的牆。",
        )
    by_wall: dict[str, list[s.Opening]] = {}
    for o in openings:
        by_wall.setdefault(o.wall_id, []).append(o)
    for wid, os_ in by_wall.items():
        os_.sort(key=lambda o: o.offset)
        for prev, nxt in itertools.pairwise(os_):
            if nxt.offset < prev.offset + prev.width:
                warn("OPENING_OVERLAP", f"牆 {wid} 上的門窗互相重疊。", [prev.id, nxt.id])

    return openings


def derive_rooms(
    final: list[FinalWall], labels: list[tuple[RawRoom, P]], warn: Warn, *, redundant: set[str] | None = None
) -> list[s.Room]:
    faces = find_faces([GraphWall(id=w.id, a=w.a, b=w.b, thickness=w.thickness) for w in final])
    if faces.dangling_wall_ids:
        warn(
            "DANGLING_WALL",
            "部分牆段沒有圍成封閉空間（未計入房間），請確認是否有缺口。",
            faces.dangling_wall_ids[:50],
        )
    used_labels: set[int] = set()
    room_drafts = []
    for f in faces.faces:
        if f.collapsed:
            warn("COLLAPSED_ROOM", "有空間過窄，扣除牆厚後無法形成房間，請確認牆的位置。", f.wall_ids[:50])
            continue
        center = [(float(x), float(y)) for x, y in f.centerline]
        mine = [
            i
            for i, (_, at) in enumerate(labels)
            if i not in used_labels and (point_in_polygon(at, f.clear) or point_in_polygon(at, center))
        ]
        used_labels.update(mine)
        if redundant is not None and structural_box(f, [labels[i][0].name for i in mine]):
            redundant.update(f.wall_ids)
            continue
        room_drafts.append((f, mine))

    if redundant is not None:
        for face, _ in room_drafts:
            redundant.difference_update(face.wall_ids)
        # Even an incomplete exterior can run straight through a box. Preserve
        # its split segment when the neighbouring room has not closed yet.
        if redundant:
            through = {p for w in final if w.id not in redundant for p in (w.a, w.b)}
            redundant.difference_update(w.id for w in final if w.a in through and w.b in through)

    rooms: list[s.Room] = []
    drafts_sorted = []
    for f, mine in room_drafts:
        if mine:
            anchor = labels[mine[0]][1]
        else:
            xs = [p[0] for p in f.clear]
            ys = [p[1] for p in f.clear]
            anchor = (sum(xs) / len(xs), sum(ys) / len(ys))
        drafts_sorted.append(((anchor[1], anchor[0]), f, mine, anchor))
    drafts_sorted.sort(key=lambda t: t[0])
    for i, (_, f, mine, anchor) in enumerate(drafts_sorted):
        rid = f"r{i + 1}"
        if mine:
            names = [labels[j][0].name.strip() for j in mine]
            name_ = "/".join(dict.fromkeys(names))[:40]
            pings = [labels[j][0].area_ping for j in mine if labels[j][0].area_ping is not None]
            area_ping = round(sum(pings), 2) if pings else None
            rtype = room_type_for(names[0])
        else:
            name_, area_ping, rtype = "未命名空間", None, "other"
            warn("UNLABELED_ROOM", "有一個空間沒有名稱，請命名或確認是否為多餘的牆。", [rid])
        clear_m2 = signed_area(f.clear) / 1e6
        if area_ping and clear_m2 > 0:
            printed_m2 = area_ping * PING_M2
            if abs(clear_m2 / printed_m2 - 1) > AREA_MISMATCH_TOL:
                warn(
                    "AREA_MISMATCH",
                    f"「{name_}」計算面積 {clear_m2 / PING_M2:.1f} 坪與圖面標示 {area_ping:g} 坪差異較大"
                    "（標示坪數可能含牆厚或公設，僅供參考）。",
                    [rid],
                )
        rooms.append(
            s.Room(
                id=rid,
                name=name_,
                type=rtype,  # type: ignore[arg-type]
                polygon=[s.Pt(x=int(p[0]), y=int(p[1])) for p in f.clear],
                edges=[
                    s.RoomEdge(wall_id=e.wall_id, side=e.side) if e else None  # type: ignore[arg-type]
                    for e in f.clear_edges
                ],
                label_at=mm_pt(anchor),
                area_ping=area_ping,
            )
        )
    orphans = [labels[i][0].name for i in range(len(labels)) if i not in used_labels]
    if orphans:
        warn(
            "ORPHAN_LABEL",
            "以下名稱找不到對應的封閉空間：" + "、".join(orphans[:10]) + "。請補上缺少的牆。",
        )
    if not rooms:
        warn("NO_ROOMS", "未能找到任何封閉的房間，請檢查牆是否相連。")

    return rooms


def postprocess(
    raw: RawExtraction,
    *,
    image_width: int,
    image_height: int,
    image_id: str,
    image_sha256: str,
    provider: str,
    model: str,
    prompt_version: str,
    plan_id: str,
    name: str,
    created_at: str,
    now: str,
    crop: s.Crop | None = None,
    defaults: s.Defaults | None = None,
    calibration: Calibration | None = None,
    area: AreaTarget | None = None,
    units: str | None = None,
    png: bytes | None = None,
    origin_px: tuple[float, float] | None = None,
) -> PostprocessResult:
    defaults = defaults or s.Defaults()
    # ---- origin & scale ---------------------------------------------------
    wall_pts = [p for w in raw.walls for p in (w.a.t(), w.b.t())]
    if origin_px is None:
        if wall_pts:
            origin_px = (min(p[0] for p in wall_pts), min(p[1] for p in wall_pts))
        else:
            origin_px = (0.0, 0.0)
        origin_px = (round(origin_px[0], 2), round(origin_px[1], 2))
    if wall_pts:
        extent_px = max(
            max(p[0] for p in wall_pts) - min(p[0] for p in wall_pts),
            max(p[1] for p in wall_pts) - min(p[1] for p in wall_pts),
        )
    else:
        extent_px = float(max(image_width, image_height))
    ext = [w.thickness_px for w in raw.walls if w.kind == "exterior"] or [w.thickness_px for w in raw.walls]
    hint = units or (raw.units_hint if raw.units_hint != "unknown" else None)
    sc = estimate_scale(
        [(d.text, d.a.t(), d.b.t()) for d in raw.dimensions],
        plan_extent_px=extent_px,
        units_hint=hint,
        exterior_thickness_px=statistics.median(ext) if ext else None,
        calibration=(calibration.a, calibration.b, calibration.length_mm) if calibration else None,
    )

    def build(k: float, applied: bool = False) -> PostprocessResult:
        warnings: list[s.PlanWarning] = []

        def warn(code: str, message: str, refs: list[str] | None = None) -> None:
            warnings.append(s.PlanWarning(code=code, message=message, refs=refs or []))

        if applied:
            assert area is not None
            warn("AREA_SCALE_APPLIED", area.note())
        else:
            for code, msg in sc.warnings:
                warn(code, msg)
        ox, oy = origin_px

        def mm(p: tuple[float, float]) -> P:
            return ((p[0] - ox) * k, (p[1] - oy) * k)

        # ---- walls ------------------------------------------------------------
        openings_mm = [(mm(o.a.t()), mm(o.b.t())) for o in raw.openings]
        work = [
            WorkWall(
                a=mm(w.a.t()),
                b=mm(w.b.t()),
                t=max(50.0, min(600.0, w.thickness_px * k)),
                kind=w.kind,
                dashed=w.style == "dashed",
            )
            for w in raw.walls
        ]
        rect = rectify(work, openings_mm)
        candidates = unit_candidates(
            raw, rect.walls, origin_px, k, crop or s.Crop(x=0, y=0, width=image_width, height=image_height)
        )
        if png and not candidates and raw.rooms:
            rect = complete(
                work,
                openings_mm,
                rect,
                [(r.name, mm(r.label_at.t())) for r in raw.rooms],
                png,
                (image_width, image_height),
                origin_px,
                k,
                crop,
            )
        final, walls = _materialize(rect, warn)
        if candidates:
            warn("MULTI_UNIT", "圖面可能包含多戶，請選擇一戶或手動框選後重新辨識。")
        review = [w.id for w in walls if w.needs_review]
        if review:
            warn("DASHED_PARTITIONS_REVIEW", "虛線隔間待確認，請選取標示的牆面確認或刪除。", review[:50])
        wall_index = {w.id: i for i, w in enumerate(final)}

        # ---- openings ---------------------------------------------------------
        placed: list[tuple[int, int, s.Opening]] = []
        unplaced: list[s.UnplacedOpening] = []
        for ro, (ja, jb) in zip(raw.openings, openings_mm, strict=True):
            hosted = host_opening(final, ja, jb)
            if hosted is None:
                unplaced.append(
                    s.UnplacedOpening(
                        type=ro.type,
                        a_px=s.PxPoint(x=ro.a.x, y=ro.a.y),
                        b_px=s.PxPoint(x=ro.b.x, y=ro.b.y),
                        label=ro.label,
                    )
                )
                continue
            wall, offset, end = hosted
            height, sill = _opening_defaults(ro.type, ro.label, defaults)
            swing = None
            if ro.type == "door" and ro.hinge_at is not None and ro.swing_toward is not None:
                du = unit(sub(wall.b, wall.a))
                th = dot(sub(mm(ro.hinge_at.t()), wall.a), du)
                hinge = "a" if abs(th - offset) <= abs(th - end) else "b"
                swing = s.Swing(hinge=hinge, side=_side_of(wall, mm(ro.swing_toward.t())))
            placed.append(
                (
                    wall_index[wall.id],
                    offset,
                    s.Opening(
                        id="tmp",
                        wall_id=wall.id,
                        type=ro.type,
                        offset=offset,
                        width=end - offset,
                        height=height,
                        sill=sill,
                        swing=swing,
                        label=ro.label,
                        assumed=["height", "sill"],
                    ),
                )
            )
        openings = finish_openings(placed, len(unplaced), warn)

        # ---- rooms ------------------------------------------------------------
        labels = [(r, mm(r.label_at.t())) for r in raw.rooms]
        redundant: set[str] = set()
        rooms = derive_rooms(final, labels, warn, redundant=redundant)
        redundant.difference_update(o.wall_id for o in openings)
        walls = [w for w in walls if w.id not in redundant]
        for warning in warnings:
            if warning.code == "DANGLING_WALL":
                warning.refs = [ref for ref in warning.refs if ref not in redundant]
        warnings[:] = [w for w in warnings if w.code != "DANGLING_WALL" or w.refs]
        furniture = (
            place_observed_furniture(
                FurnitureObservation(
                    f.kind,
                    *mm(f.center.t()),
                    label=f.label,
                    width_mm=f.width_px * k if f.width_px is not None else None,
                    depth_mm=f.depth_px * k if f.depth_px is not None else None,
                    rotation_deg=f.rotation_deg,
                    confidence=f.confidence,
                )
                for f in raw.furniture
            )
            if raw.furniture
            else []
        )
        if furniture:
            infer_rooms(rooms, furniture, warnings)
        interior = [r for r in rooms if is_interior(r)]
        total = sum(map(area_m2, interior))
        for room in interior:
            if total > 40 and area_m2(room) > total * 0.6:
                warn(
                    "ROOM_NOT_SPLIT",
                    f"房間未分割：「{room.name}」超過室內面積六成，請檢查是否漏畫隔間。",
                    [room.id],
                )
        suggestion = None if candidates else suggest_scale(raw.area_labels, rooms, k)

        # ---- columns & annotations -------------------------------------------
        columns = [
            s.Column(id=f"c{i + 1}", polygon=[mm_pt(mm(p.t())) for p in c.polygon])
            for i, c in enumerate(raw.columns)
        ]
        if columns:
            warn(
                "COLUMN_NOT_MODELED",
                "偵測到柱子；試行版的立面與 3D 尚未扣除柱位，相關尺寸請現場確認。",
                [c.id for c in columns[:50]],
            )
        annotations = []
        for r in sc.readings:
            if r.value_mm is None:
                continue
            measured = r.length_px * k
            annotations.append(
                s.DimensionAnnotation(
                    text=r.text[:40],
                    value_mm=round(r.value_mm),
                    a=mm_pt(mm(r.a)),
                    b=mm_pt(mm(r.b)),
                    axis=r.axis,
                    used_for_scale=not applied and r.inlier and sc.method == "dimension_text",
                    residual_pct=round((r.value_mm - measured) / r.value_mm * 100, 2),
                )
            )

        plan = s.PlanV1(
            id=plan_id,
            name=name,
            defaults=defaults,
            source=s.Source(
                image_id=image_id,
                crop=crop,
                width_px=image_width,
                height_px=image_height,
                transform=s.Transform(mm_per_px=k, origin_px=s.PxPoint(x=ox, y=oy)),
                scale_method="user_area" if applied else sc.method,
                scale_confidence=1 if applied else sc.confidence,
            ),
            walls=walls,
            openings=openings,
            rooms=rooms,
            furniture=furniture or None,
            columns=columns,
            annotations=annotations,
            extraction=s.Extraction(
                provider=provider,  # type: ignore[arg-type]
                model=model,
                at=now,
                image_sha256=image_sha256,
                prompt_version=prompt_version,
                needs_calibration=not applied and sc.method != "user_calibration",
                area_labels=raw.area_labels or None,
                scale_suggestion=suggestion,
                unit_candidates=candidates or None,
                warnings=warnings[: s.MAX_WARNINGS],
                unplaced_openings=unplaced,
            ),
            meta=s.Meta(created_at=created_at, updated_at=now),
        )
        # Round-trip through validation so the draft is guaranteed structurally valid.
        plan = s.PlanV1.model_validate(plan.model_dump(by_alias=True))
        return PostprocessResult(plan=plan, origin_px=origin_px)

    k = sc.mm_per_px
    baseline = build(k)
    if area is None:
        return baseline

    def fallback(code: str, message: str) -> PostprocessResult:
        extraction = baseline.plan.extraction
        assert extraction is not None
        extraction.warnings = [s.PlanWarning(code=code, message=message), *extraction.warnings][
            : s.MAX_WARNINGS
        ]
        return baseline

    measured = sum(map(area_m2, baseline.plan.rooms))
    if measured <= 0:
        return fallback(
            "AREA_SCALE_NO_ROOMS",
            "無法依坪數換算比例尺：圖面未辨識出封閉空間，已沿用原本的比例推估，請在平面校正手動校正。",
        )

    # Recompute clear polygons after thickness clamping and millimetre snapping.
    for _ in range(5):
        px_area = measured * 1e6 / k**2
        k = math.sqrt(area.m2 * 1e6 / px_area)
        if not 0.5 <= k <= 10000 or extent_px * k > s.MAX_COORD:
            break
        try:
            candidate = build(k, applied=True)
        except ValueError:
            # Other geometry (e.g. annotations) may exceed schema limits too.
            break
        measured = sum(map(area_m2, candidate.plan.rooms))
        if measured <= 0:
            break
        if abs(measured / area.m2 - 1) <= 0.001:
            return candidate
    else:
        if abs(measured / area.m2 - 1) < 0.01:
            return candidate
    return fallback(
        "AREA_SCALE_OUT_OF_RANGE",
        "依坪數換算出的比例尺超出合理範圍，已沿用原本的比例推估，請確認坪數或在平面校正手動校正。",
    )
