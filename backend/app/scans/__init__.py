"""Metric scan intake. No upload is persisted or sent to a provider."""

from statistics import median

from ..errors import ApiError
from ..plan import schema as s
from ..plan.geometry import P, add, dot, scale, sub
from ..plan.postprocess import build_walls, derive_rooms, finish_openings, host_opening, mm_pt
from ..plan.rectify import WorkWall
from .roomplan import CapturedRoom, embedded_room, read_room


def _distance_sq(point: P, wall: WorkWall) -> float:
    direction = sub(wall.b, wall.a)
    t = dot(sub(point, wall.a), direction) / dot(direction, direction)
    diff = sub(point, add(wall.a, scale(direction, max(0, min(1, t)))))
    return dot(diff, diff)


def _build(room: CapturedRoom, fmt: str, current: s.PlanV1, now: str) -> s.PlanV1:
    warnings = []

    def warn(code, message, refs=None):
        warnings.append(s.PlanWarning(code=code, message=message, refs=refs or []))

    segments = [w.endpoints() for w in room.walls]
    origin = tuple(min(pt[i] for segment in segments for pt in segment) for i in (0, 1))
    if any(w.dimensions[2] < 0.05 or w.dimensions[2] > 0.6 for w in room.walls):
        warn("WALL_THICKNESS_ASSUMED", "無牆厚資料或超出範圍的牆段以 120 mm 估算，請現場確認。")
    work = []
    for (a, b), surface in zip(segments, room.walls, strict=True):
        thickness = 1000 * surface.dimensions[2]
        work.append(
            WorkWall(sub(a, origin), sub(b, origin), thickness if 50 <= thickness <= 600 else 120, "interior")
        )
    observations = []
    for kind, group in (("door", room.doors), ("window", room.windows), ("opening", room.openings)):
        for surface in group:
            a, b = surface.endpoints()
            observations.append((kind, surface, sub(a, origin), sub(b, origin)))
    final, walls = build_walls(work, [(a, b) for _, _, a, b in observations], warn)
    if not walls or len(walls) > s.MAX_WALLS:
        raise ValueError("no usable walls or too many intersections")
    # Split segments inherit the height of the closest original surface.
    for w, f in zip(walls, final, strict=True):
        midpoint = scale(add(f.a, f.b), 0.5)
        index = min(range(len(work)), key=lambda i: _distance_sq(midpoint, work[i]))
        w.height = room.walls[index].height
    floor = room.floor
    placed, unplaced = [], []
    order = {w.id: i for i, w in enumerate(final)}
    for kind, surface, a, b in observations:
        height = surface.height
        sill = max(0, round(1000 * (surface.bottom - floor)))
        host = host_opening(final, a, b)
        if not host:
            unplaced.append(s.ScanOpening(type=kind, a=mm_pt(a), b=mm_pt(b), height=height, sill=sill))
            continue
        wall, offset, end = host
        opening = s.Opening(
            id="tmp",
            wall_id=wall.id,
            type=kind,
            offset=offset,
            width=end - offset,
            height=height,
            sill=sill,
            assumed=["swing"] if kind == "door" else [],
        )
        placed.append((order[wall.id], offset, opening))
    openings = finish_openings(placed, len(unplaced), warn)
    rooms = derive_rooms(final, [], warn)
    height = round(median(w.height for w in room.walls))
    return s.PlanV1(
        id=current.id,
        name=current.name,
        meta=s.Meta(created_at=current.meta.created_at, updated_at=now),
        defaults=s.Defaults(
            wall_height=height, ceiling_height=height, door_height=current.defaults.door_height
        ),
        walls=[s.Wall.model_validate(w.model_dump()) for w in walls],
        openings=openings,
        rooms=rooms,
        scan=s.ScanInfo(
            format=fmt, approximate=False, warnings=warnings[: s.MAX_WARNINGS], unplaced_openings=unplaced
        ),
    )


def import_scan(data: bytes, current: s.PlanV1, now: str) -> s.PlanV1:
    try:
        if data.startswith(b"PK"):
            return _build(embedded_room(data), "usdz", current, now)
        return _build(read_room(data), "roomplan", current, now)
    except (ValueError, ArithmeticError, RecursionError) as exc:
        raise ApiError(422, "INVALID_SCAN", "無法解析單層掃描資料，請檢查牆面、尺寸和座標。") from exc
