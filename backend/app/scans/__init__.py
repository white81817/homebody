"""Metric scan intake. No upload is persisted or sent to a provider."""

import struct
from statistics import median

from ..errors import ApiError
from ..plan import schema as s
from ..plan.geometry import P, add, dot, scale, sub
from ..plan.postprocess import build_walls, derive_rooms, finish_openings, host_opening, mm_pt
from ..plan.rectify import WorkWall
from ..security.sniff import sniff
from .mesh import glb_triangles, obj_triangles, slice_walls
from .roomplan import embedded_room, read_room


def _distance_sq(point: P, wall: WorkWall) -> float:
    direction = sub(wall.b, wall.a)
    t = dot(sub(point, wall.a), direction) / dot(direction, direction)
    diff = sub(point, add(wall.a, scale(direction, max(0, min(1, t)))))
    return dot(diff, diff)


def _build(data: bytes, fmt: str, current: s.PlanV1, now: str) -> s.PlanV1:
    warnings = []

    def warn(code, message, refs=None):
        warnings.append(s.PlanWarning(code=code, message=message, refs=refs or []))

    observations = []
    room = None
    if fmt in ("glb", "obj"):
        warn("SCAN_APPROXIMATE", "網格切面僅為近似估算，牆厚預設 120 mm。請核對牆面、高度、尺寸並補上門窗。")
        work, wall_height = slice_walls(glb_triangles(data) if fmt == "glb" else obj_triangles(data))
    else:
        room = embedded_room(data) if fmt == "usdz" else read_room(data)
        segments = [w.endpoints() for w in room.walls]
        origin = tuple(min(pt[i] for segment in segments for pt in segment) for i in (0, 1))
        if any(w.dimensions[2] < 0.05 or w.dimensions[2] > 0.6 for w in room.walls):
            warn("WALL_THICKNESS_ASSUMED", "無牆厚資料或超出範圍的牆段以 120 mm 估算，請現場確認。")
        work = []
        for (a, b), surface in zip(segments, room.walls, strict=True):
            thickness = 1000 * surface.dimensions[2]
            work.append(
                WorkWall(
                    sub(a, origin), sub(b, origin), thickness if 50 <= thickness <= 600 else 120, "interior"
                )
            )
        floor = room.floor
        for kind, group in (("door", room.doors), ("window", room.windows), ("opening", room.openings)):
            for surface in group:
                a, b = surface.endpoints()
                sill = max(0, round(1000 * (surface.bottom - floor)))
                observations.append((kind, surface.height, sill, sub(a, origin), sub(b, origin)))
    final, walls = build_walls(work, [(a, b) for _, _, _, a, b in observations], warn)
    if not walls or len(walls) > s.MAX_WALLS:
        raise ValueError("no usable walls or too many intersections")
    if room is not None:
        wall_height = round(median(w.height for w in room.walls))
        # Split segments inherit the height of the closest original surface.
        for w, f in zip(walls, final, strict=True):
            midpoint = scale(add(f.a, f.b), 0.5)
            index = min(range(len(work)), key=lambda i: _distance_sq(midpoint, work[i]))
            w.height = room.walls[index].height
    else:
        for w in walls:
            w.confidence = 0.4
    placed, unplaced = [], []
    order = {w.id: i for i, w in enumerate(final)}
    for kind, height, sill, a, b in observations:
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
    return s.PlanV1(
        id=current.id,
        name=current.name,
        meta=s.Meta(created_at=current.meta.created_at, updated_at=now),
        defaults=s.Defaults(
            wall_height=wall_height, ceiling_height=wall_height, door_height=current.defaults.door_height
        ),
        walls=[s.Wall.model_validate(w.model_dump()) for w in walls],
        openings=openings,
        rooms=rooms,
        scan=s.ScanInfo(
            format=fmt,
            approximate=room is None,
            warnings=warnings[: s.MAX_WARNINGS],
            unplaced_openings=unplaced,
        ),
    )


FORMATS = {"glb": "glb", "obj": "obj", "zip": "usdz", "json": "roomplan"}


def import_scan(data: bytes, current: s.PlanV1, now: str) -> s.PlanV1:
    """Dispatch on magic bytes only (never the extension or Content-Type)."""
    kind = sniff(data)
    if kind in ("blend", "compressed"):
        raise ApiError(
            415, "BLEND_NOT_ACCEPTED", "不接受 .blend 或壓縮檔，請匯出 GLB、OBJ、USDZ 或 RoomPlan JSON。"
        )
    try:
        fmt = FORMATS.get(kind or "")
        if fmt is None:
            raise ValueError("unrecognised scan content")
        return _build(data, fmt, current, now)
    except (
        ValueError,
        ArithmeticError,
        RecursionError,
        IndexError,
        KeyError,
        TypeError,
        AttributeError,
        struct.error,
    ) as exc:
        raise ApiError(422, "INVALID_SCAN", "無法解析單層掃描資料，請檢查牆面、尺寸和座標。") from exc
