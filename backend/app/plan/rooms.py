"""Room derivation by bounded-face traversal of the planar wall graph.

Input walls must already be rectified: split at every junction, so walls only
meet at endpoints (see :func:`app.plan.rectify.split_at_junctions`).

Algorithm (replaces the legacy DFS cycle finder, see review #5):
1. Prune dangling edges (degree-1 nodes) iteratively — they cannot bound a room.
2. For every node, sort outgoing half-edges by angle.
3. Walk every directed half-edge exactly once: from ``u→v`` continue with the
   half-edge that precedes ``v→u`` in v's angular order. With y-down
   coordinates this traces bounded faces clockwise on screen (positive
   shoelace area) and each component's outer boundary negatively, so outer
   faces are discarded by sign.
4. Offset every face edge inward by *its own* wall's half-thickness and
   intersect consecutive offset lines → the clear (inside-face) polygon.

The result does not depend on wall order or wall direction.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .geometry import (
    P,
    add,
    cross,
    dot,
    is_simple_polygon,
    line_intersection,
    right_normal,
    scale,
    signed_area,
    sub,
    unit,
)

Node = tuple[int, int]


@dataclass(frozen=True)
class GraphWall:
    id: str
    a: Node
    b: Node
    thickness: float


@dataclass
class FaceEdge:
    wall_id: str
    side: str  # side of the wall facing into the room: "left" | "right"


@dataclass
class Face:
    centerline: list[Node]
    """Node cycle (clockwise on screen)."""
    wall_ids: list[str]
    """``wall_ids[i]`` is the wall between ``centerline[i]`` and ``centerline[i+1]``."""
    clear: list[P] = field(default_factory=list)
    clear_edges: list[FaceEdge | None] = field(default_factory=list)
    collapsed: bool = False

    @property
    def centerline_area(self) -> float:
        return signed_area([(float(x), float(y)) for x, y in self.centerline])

    @property
    def clear_area(self) -> float:
        return signed_area(self.clear) if self.clear else 0.0


@dataclass
class FaceResult:
    faces: list[Face]
    dangling_wall_ids: list[str]


def find_faces(walls: list[GraphWall]) -> FaceResult:
    # Undirected multigraph keyed by node; drop zero-length and duplicate edges.
    edges: dict[frozenset[Node], GraphWall] = {}
    for w in walls:
        if w.a == w.b:
            continue
        key = frozenset((w.a, w.b))
        if key not in edges:
            edges[key] = w

    adj: dict[Node, set[Node]] = {}
    for key in edges:
        u, v = tuple(key)
        adj.setdefault(u, set()).add(v)
        adj.setdefault(v, set()).add(u)

    # 1. prune dangling edges
    dangling: list[str] = []
    stack = [n for n, nb in adj.items() if len(nb) == 1]
    while stack:
        n = stack.pop()
        if n not in adj or len(adj[n]) != 1:
            continue
        (m,) = adj[n]
        dangling.append(edges[frozenset((n, m))].id)
        adj[n].discard(m)
        adj[m].discard(n)
        del adj[n]
        if len(adj[m]) == 1:
            stack.append(m)
        elif not adj[m]:
            del adj[m]

    # 2. angular order of outgoing half-edges
    order: dict[Node, list[Node]] = {}
    for n, nbs in adj.items():
        order[n] = sorted(nbs, key=lambda m, n=n: math.atan2(m[1] - n[1], m[0] - n[0]))

    # 3. trace faces
    visited: set[tuple[Node, Node]] = set()
    faces: list[Face] = []
    for u in sorted(order):
        for v in order[u]:
            if (u, v) in visited:
                continue
            cycle: list[Node] = []
            a, b = u, v
            guard = 0
            while (a, b) not in visited:
                visited.add((a, b))
                cycle.append(a)
                nbs = order[b]
                i = nbs.index(a)
                a, b = b, nbs[i - 1]
                guard += 1
                if guard > 100_000:  # pragma: no cover - defensive
                    raise RuntimeError("face traversal did not terminate")
            area = signed_area([(float(x), float(y)) for x, y in cycle])
            if area <= 0:
                continue  # outer boundary of a component (or degenerate)
            wall_ids = [
                edges[frozenset((cycle[i], cycle[(i + 1) % len(cycle)]))].id for i in range(len(cycle))
            ]
            faces.append(Face(centerline=cycle, wall_ids=wall_ids))

    by_id = {w.id: w for w in walls}
    for f in faces:
        _inset(f, by_id)
    return FaceResult(faces=faces, dangling_wall_ids=sorted(set(dangling)))


def _inset(face: Face, walls: dict[str, GraphWall]) -> None:
    pts = [(float(x), float(y)) for x, y in face.centerline]
    n = len(pts)
    dirs: list[P] = []
    halves: list[float] = []
    sides: list[str] = []
    for i in range(n):
        p, q = pts[i], pts[(i + 1) % n]
        dirs.append(unit(sub(q, p)))
        w = walls[face.wall_ids[i]]
        halves.append(w.thickness / 2.0)
        # Room is on the right of p→q (clockwise face). Same direction as the
        # wall's a→b means the room sees the wall's right side.
        same = (face.centerline[i], face.centerline[(i + 1) % n]) == (w.a, w.b)
        sides.append("right" if same else "left")

    def offset_point(i: int, base: P) -> P:
        return add(base, scale(right_normal(dirs[i]), halves[i]))

    # corners[i] = clear points at node i (between edge i-1 and edge i)
    corners: list[list[P]] = []
    for i in range(n):
        prev = (i - 1) % n
        d0, d1 = dirs[prev], dirs[i]
        c = cross(d0, d1)
        if abs(c) < 1e-9:
            p0 = offset_point(prev, pts[i])
            p1 = offset_point(i, pts[i])
            if dot(d0, d1) > 0 and abs(halves[prev] - halves[i]) < 1e-6:
                corners.append([p1])
            else:
                corners.append([p0, p1])  # step between different thicknesses
        else:
            x = line_intersection(offset_point(prev, pts[prev]), d0, offset_point(i, pts[i]), d1)
            assert x is not None
            corners.append([x])

    clear: list[P] = []
    clear_edges: list[FaceEdge | None] = []
    for i in range(n):
        cps = corners[i]
        for j, p in enumerate(cps):
            clear.append((round(p[0]), round(p[1])))
            if j < len(cps) - 1:
                clear_edges.append(None)  # jog inside a corner
        clear_edges.append(FaceEdge(wall_id=face.wall_ids[i], side=sides[i]))

    # Drop zero-length edges produced by rounding.
    cleaned: list[P] = []
    cleaned_edges: list[FaceEdge | None] = []
    for p, e in zip(clear, clear_edges, strict=True):
        if cleaned and cleaned[-1] == p:
            cleaned_edges[-1] = e  # the zero-length edge disappears
            continue
        cleaned.append(p)
        cleaned_edges.append(e)
    if len(cleaned) > 1 and cleaned[0] == cleaned[-1]:
        cleaned.pop()
        cleaned_edges.pop()

    face.clear = cleaned
    face.clear_edges = cleaned_edges
    face.collapsed = len(cleaned) < 3 or signed_area(cleaned) <= 0 or not is_simple_polygon(cleaned)


def structural_box(face: Face, labels: list[str]) -> bool:
    """Only compact, tiny anonymous faces or explicitly marked shafts/columns."""
    names = {name.strip().lower() for name in labels} - {"", "未命名空間"}
    if names - {"柱", "柱子", "結構柱", "管道", "管道間", "管道井", "column", "shaft"}:
        return False
    area = abs(face.clear_area)
    if names:
        return area < 1_500_000
    perimeter = sum(math.dist(p, face.clear[i - 1]) for i, p in enumerate(face.clear))
    # Rectangle aspect ratio up to roughly 3:1, independent of orientation.
    return 0 < area < 850_000 and perimeter**2 <= 22 * area
