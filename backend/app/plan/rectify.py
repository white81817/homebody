"""Wall cleanup in millimetre space: angle snap, line alignment, collinear merge,
door-gap bridging, direction-aware endpoint snapping, 10 mm quantisation and
splitting at every junction.

Every step is independent of input order (results are sorted at the end).
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass

from .geometry import P, cross, dist, dot, line_intersection, segment_intersection, sub, unit

ANGLE_SNAP_DEG = 3.0
LINE_CLUSTER_MM = 50.0
GRID_MM = 10
MIN_WALL_MM = 100.0
KIND_RANK = {"partition": 0, "interior": 1, "exterior": 2}


@dataclass
class WorkWall:
    a: P
    b: P
    t: float
    kind: str
    dashed: bool = False
    orient: str = "o"  # "h" | "v" | "o"

    @property
    def length(self) -> float:
        return dist(self.a, self.b)


@dataclass(frozen=True)
class FinalWall:
    id: str
    a: tuple[int, int]
    b: tuple[int, int]
    thickness: int
    kind: str
    dashed: bool = False


@dataclass
class RectifyResult:
    walls: list[FinalWall]
    short_dropped: int
    angled: list[str]


def snap_tol(t1: float, t2: float) -> float:
    return min(280.0, max(160.0, 1.25 * max(t1, t2)))


def _orient(w: WorkWall) -> str:
    dx, dy = w.b[0] - w.a[0], w.b[1] - w.a[1]
    ang = math.degrees(math.atan2(abs(dy), abs(dx)))
    if ang <= ANGLE_SNAP_DEG:
        return "h"
    if ang >= 90 - ANGLE_SNAP_DEG:
        return "v"
    return "o"


def _angle_snap(walls: list[WorkWall]) -> None:
    for w in walls:
        w.orient = _orient(w)
        if w.orient == "h":
            y = (w.a[1] + w.b[1]) / 2
            w.a, w.b = (w.a[0], y), (w.b[0], y)
        elif w.orient == "v":
            x = (w.a[0] + w.b[0]) / 2
            w.a, w.b = (x, w.a[1]), (x, w.b[1])
        # canonical direction: a < b lexicographically
        if (w.b[0], w.b[1]) < (w.a[0], w.a[1]):
            w.a, w.b = w.b, w.a


def _cluster_lines(walls: list[WorkWall]) -> None:
    """Align near-identical axis lines (length-weighted mean)."""
    for orient, coord in (("h", 1), ("v", 0)):
        group = sorted((w for w in walls if w.orient == orient), key=lambda w: w.a[coord])
        clusters: list[list[WorkWall]] = []
        for w in group:
            # Allow extra lateral jitter only for end-to-end continuations.
            cluster = clusters[-1] if clusters else []
            offset = w.a[coord] - cluster[0].a[coord] if cluster else math.inf
            if offset <= LINE_CLUSTER_MM or (
                offset <= 110
                and any(min(dist(v.b, w.a), dist(w.b, v.a)) <= snap_tol(v.t, w.t) for v in cluster)
            ):
                clusters[-1].append(w)
            else:
                clusters.append([w])
        for c in clusters:
            total = sum(max(w.length, 1.0) for w in c)
            value = sum(w.a[coord] * max(w.length, 1.0) for w in c) / total
            for w in c:
                if coord == 1:
                    w.a, w.b = (w.a[0], value), (w.b[0], value)
                else:
                    w.a, w.b = (value, w.a[1]), (value, w.b[1])


def _gap_bridged(
    line_orient: str, line_coord: float, lo: float, hi: float, t: float, openings: list[tuple[P, P]]
) -> bool:
    """Is the gap [lo, hi] on this axis line filled by an observed opening?"""
    along = 0 if line_orient == "h" else 1
    across = 1 - along
    for oa, ob in openings:
        if abs(oa[across] - line_coord) > t / 2 + 100 or abs(ob[across] - line_coord) > t / 2 + 100:
            continue
        o_lo, o_hi = sorted((oa[along], ob[along]))
        if o_lo - 100 <= lo and hi <= o_hi + 100:
            return True
    return False


def _merge_collinear(walls: list[WorkWall], openings: list[tuple[P, P]]) -> list[WorkWall]:
    out = [w for w in walls if w.orient == "o"]
    for orient, coord in (("h", 1), ("v", 0)):
        along = 1 - coord
        lines: dict[float, list[WorkWall]] = {}
        for w in walls:
            if w.orient == orient:
                lines.setdefault(round(w.a[coord], 6), []).append(w)
        for line_value, ws in lines.items():
            ws.sort(key=lambda w: (w.a[along], w.b[along]))
            cur = ws[0]
            merged: list[WorkWall] = []
            for nxt in ws[1:]:
                gap = nxt.a[along] - cur.b[along]
                similar = abs(cur.t - nxt.t) <= 40 and cur.dashed == nxt.dashed
                overlap = gap < 0 or (gap == 0 and cur.dashed == nxt.dashed)
                bridged = gap > 0 and _gap_bridged(
                    orient, line_value, cur.b[along], nxt.a[along], max(cur.t, nxt.t), openings
                )
                close = 0 < gap <= snap_tol(cur.t, nxt.t) and not any(
                    max(abs(a[coord] - line_value), abs(b[coord] - line_value)) <= max(cur.t, nxt.t) / 2 + 100
                    and min(a[along], b[along]) < nxt.a[along]
                    and max(a[along], b[along]) > cur.b[along]
                    for a, b in openings
                )
                if overlap or (similar and (close or bridged)):
                    end = max(cur.b[along], nxt.b[along])
                    cur = WorkWall(
                        a=cur.a,
                        b=(end, line_value) if coord == 1 else (line_value, end),
                        t=max(cur.t, nxt.t),
                        kind=max(cur.kind, nxt.kind, key=KIND_RANK.__getitem__),
                        dashed=cur.dashed or nxt.dashed,
                        orient=orient,
                    )
                else:
                    if close:
                        # different thickness, touching: meet at the midpoint
                        mid = (cur.b[along] + nxt.a[along]) / 2
                        if coord == 1:
                            cur.b = (mid, line_value)
                            nxt.a = (mid, line_value)
                        else:
                            cur.b = (line_value, mid)
                            nxt.a = (line_value, mid)
                    merged.append(cur)
                    cur = nxt
            merged.append(cur)
            out.extend(merged)
    return out


def _snap_endpoints(walls: list[WorkWall], openings: list[tuple[P, P]]) -> None:
    """Move each endpoint along its own wall's line to meet a crossing wall's line."""
    sin_min = math.sin(math.radians(10))
    moves: list[tuple[WorkWall, str, P]] = []
    for w in walls:
        if w.length < 1e-6:
            continue
        dw = unit(sub(w.b, w.a))
        for end in ("a", "b"):
            p = w.a if end == "a" else w.b
            best: tuple[float, P] | None = None
            for v in walls:
                if v is w or v.length < 1e-6:
                    continue
                dv = unit(sub(v.b, v.a))
                if abs(cross(dw, dv)) < sin_min:
                    continue
                x = line_intersection(p, dw, v.a, dv)
                if x is None:
                    continue
                tol = snap_tol(w.t, v.t)
                d = dist(x, p)
                # Do not collapse short returns onto their opposite end.
                opposite = w.b if end == "a" else w.a
                if d > tol or (d > 0 and dist(x, opposite) < max(MIN_WALL_MM, w.length / 2)):
                    continue
                s = dot(sub(x, v.a), dv)
                if s < -tol or s > v.length + tol:
                    continue
                if best is None or d < best[0]:
                    best = (d, x)
            if best is None or best[0] <= 1e-9:
                continue
            # Never shift an endpoint across a jamb or into an observed opening.
            lo, hi = sorted((0.0, dot(sub(best[1], p), dw)))
            if any(
                max(abs(cross(sub(q, p), dw)) for q in (a, b)) <= w.t / 2 + 100
                and min(dot(sub(q, p), dw) for q in (a, b)) < hi
                and max(dot(sub(q, p), dw) for q in (a, b)) > lo
                for a, b in openings
            ):
                continue
            moves.append((w, end, best[1]))
    for w, end, x in moves:
        if end == "a":
            w.a = x
        else:
            w.b = x


def _quantize(p: P) -> tuple[int, int]:
    return (round(p[0] / GRID_MM) * GRID_MM, round(p[1] / GRID_MM) * GRID_MM)


def _split(
    walls: list[tuple[tuple[int, int], tuple[int, int], int, str, bool]],
) -> list[tuple[tuple[int, int], tuple[int, int], int, str, bool]]:
    cuts = 0
    pts: list[list[tuple[int, int]]] = [[] for _ in walls]
    for i in range(len(walls)):
        a, b = walls[i][0], walls[i][1]
        for j in range(i + 1, len(walls)):
            c, d = walls[j][0], walls[j][1]
            x = segment_intersection(a, b, c, d, eps=1e-9)
            if x is None:
                continue
            cuts += 1
            if cuts > 10000:
                raise ValueError("too many wall intersections")
            q = (round(x[0]), round(x[1]))
            if q not in (a, b):
                pts[i].append(q)
            if q not in (c, d):
                pts[j].append(q)
    out = []
    for (a, b, t, kind, dashed), extra in zip(walls, pts, strict=True):
        d = sub(b, a)
        stations = sorted(set([a, b, *extra]), key=lambda q: dot(sub(q, a), d))
        for p, q in itertools.pairwise(stations):
            if p != q:
                out.append((p, q, t, kind, dashed))
    return out


def rectify(walls: list[WorkWall], openings: list[tuple[P, P]]) -> RectifyResult:
    short_dropped = 0
    ws = []
    for w in walls:
        if w.length < MIN_WALL_MM:
            short_dropped += 1
            continue
        ws.append(WorkWall(a=w.a, b=w.b, t=w.t, kind=w.kind, dashed=w.dashed))
    _angle_snap(ws)
    ws.sort(key=lambda w: (w.a, w.b, w.t, w.kind, w.dashed))
    _cluster_lines(ws)
    ws = _merge_collinear(ws, openings)
    _snap_endpoints(ws, openings)

    quantized = []
    for w in ws:
        a, b = _quantize(w.a), _quantize(w.b)
        if b < a:
            a, b = b, a
        if dist(a, b) < MIN_WALL_MM:
            short_dropped += 1
            continue
        quantized.append((a, b, round(w.t / GRID_MM) * GRID_MM, w.kind, w.dashed))
    # exact duplicates (e.g. a wall drawn twice) collapse here
    quantized = sorted(set(quantized))

    pieces = _split(quantized)
    final: dict[tuple[tuple[int, int], tuple[int, int]], tuple[int, str, bool]] = {}
    for a, b, t, kind, dashed in pieces:
        if dist(a, b) < MIN_WALL_MM:
            short_dropped += 1
            continue
        key = (a, b) if a <= b else (b, a)
        if key in final:  # overlapping duplicates: keep the thicker / more exterior one
            t0, k0, d0 = final[key]
            dashed |= d0
            t = max(t, t0)
            kind = max(kind, k0, key=KIND_RANK.__getitem__)
        final[key] = (max(50, min(600, t)), kind, dashed)

    ordered = sorted(final.items(), key=lambda kv: (kv[0][0][1], kv[0][0][0], kv[0][1][1], kv[0][1][0]))
    result = [
        FinalWall(id=f"w{i + 1}", a=a, b=b, thickness=t, kind=kind, dashed=dashed)
        for i, ((a, b), (t, kind, dashed)) in enumerate(ordered)
    ]
    angled = [w.id for w in result if w.a[0] != w.b[0] and w.a[1] != w.b[1]]
    return RectifyResult(walls=result, short_dropped=short_dropped, angled=angled)
