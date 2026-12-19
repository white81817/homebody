"""Deterministic furniture solver: intents in, validated coordinates out. All lengths in plan mm.

Every placement must
- lie fully inside the clear room polygon (also non-convex / L-shaped rooms) and off walls/columns,
- not overlap other furniture (new or kept) nor its clearance zone
  (600 mm beside beds, 600 mm in front of wardrobes/desks/cabinets),
- keep door landings and swing arcs clear, and keep tall items out of window fronts,
- keep an ~800 mm walkable path from every door into the room and to each item's use side
  (checked by a flood fill on a 100 mm grid).
Items that cannot be placed after trying alternative walls/offsets/rotations are dropped with a
zh-TW warning. Variants are deterministic themes over the same intents.
"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import islice

from ..api.models import LayoutVariant, LayoutWarning, RoomCount
from ..catalog import CatalogItem
from ..vision.layout import Context, Intent, Proposal, RoomIntents
from .geometry import (
    P,
    add,
    canonical_polygon,
    dist,
    dot,
    is_simple_polygon,
    point_in_polygon,
    right_normal,
    scale,
    sub,
    unit,
)
from .schema import FurnitureInstance, FurnitureSize, PlanV1, Pt, Room

GRID = 100  # circulation grid pitch
PATH_HALF = 400  # 800 mm walking path
WALL_HALF = 250  # a path may pass a wall face this close (600 mm corridors stay walkable)
LANDING = 800  # clear depth in front of every door / opening, both sides
TALL_MM = 1200
MAX_CANDIDATES = 120
MAX_CELLS = 40_000

Cell = tuple[int, int]


def xy(p: Pt) -> P:
    return p.x, p.y


def axis(angle: float) -> P:
    return math.cos(math.radians(angle)), math.sin(math.radians(angle))


@dataclass(frozen=True, slots=True)
class Box:
    """Oriented rectangle: centre, unit vector along the back, width along u, depth along v.

    v = right_normal(u) points from the back to the front (into the room)."""

    c: P
    u: P
    w: float
    d: float

    @property
    def v(self) -> P:
        return right_normal(self.u)

    def radius(self, n: P) -> float:
        return (abs(dot(self.u, n)) * self.w + abs(dot(self.v, n)) * self.d) / 2

    def overlaps(self, other: Box) -> bool:
        delta = sub(self.c, other.c)
        if max(abs(delta[0]), abs(delta[1])) > (self.w + self.d + other.w + other.d) / 2:
            return False
        return all(
            abs(dot(delta, n)) < self.radius(n) + other.radius(n) - 1e-6
            for n in (self.u, self.v, other.u, other.v)
        )

    def contains(self, p: P, pad: float = 0) -> bool:
        delta = sub(p, self.c)
        return abs(dot(delta, self.u)) <= self.w / 2 + pad and abs(dot(delta, self.v)) <= self.d / 2 + pad

    def grow(self, pad: float) -> Box:
        return Box(self.c, self.u, self.w + 2 * pad, self.d + 2 * pad)

    def clearance(self, category: str) -> Box:
        if category == "bed":
            return Box(self.c, self.u, self.w + 1200, self.d)
        if category in ("wardrobe", "desk", "cabinet", "sideboard", "tv"):
            return Box(add(self.c, scale(self.v, 300)), self.u, self.w, self.d + 600)
        return self

    def access_points(self, category: str, anchor: str) -> list[list[P]]:
        """Groups of points; at least one point per group must stay reachable from a door."""
        if anchor in ("around_table", "beside_bed", "beside_sofa") or category in ("table", "coffee"):
            return []
        if category == "bed":
            return [[add(self.c, scale(self.u, s * (self.w / 2 + 450))) for s in (1, -1)]]
        return [[add(self.c, scale(self.v, self.d / 2 + 450))]]


def footprint(f: FurnitureInstance) -> Box:
    return Box(xy(f.at), axis(f.rotation), f.size.w, f.size.d)


def edges(poly: list[P]) -> Iterator[tuple[P, P]]:
    for i, a in enumerate(poly):
        yield a, poly[(i + 1) % len(poly)]


def segment(a: P, b: P, depth: float = 0) -> Box:
    return Box(scale(add(a, b), 0.5), unit(sub(b, a)), dist(a, b), depth)


def seg_dist(p: P, a: P, b: P) -> float:
    ab = sub(b, a)
    t = max(0.0, min(1.0, dot(sub(p, a), ab) / (dot(ab, ab) or 1)))
    return dist(p, add(a, scale(ab, t)))


def occupants(plan: PlanV1, room: Room) -> list[str]:
    poly = list(map(xy, room.polygon))
    return [f.id for f in plan.furniture or [] if point_in_polygon(xy(f.at), poly)]


@dataclass(frozen=True)
class SwingArc:
    quadrant: Box
    hinge: P
    radius: float

    def hits(self, box: Box) -> bool:
        # The swept leaf lies in the quadrant square AND within the hinge disk.
        if not self.quadrant.overlaps(box):
            return False
        delta = sub(self.hinge, box.c)
        dx = max(0, abs(dot(delta, box.u)) - box.w / 2)
        dy = max(0, abs(dot(delta, box.v)) - box.d / 2)
        return math.hypot(dx, dy) < self.radius


@dataclass(frozen=True)
class Door:
    c: P
    u: P
    thickness: float


class Site:
    def __init__(self, plan: PlanV1):
        walls = {w.id: w for w in plan.walls}
        self.walls = [segment(xy(w.a), xy(w.b), w.thickness) for w in plan.walls if w.a != w.b]
        self.solid = self.walls.copy()
        # Conservative column bounds also work for non-convex columns.
        for column in plan.columns:
            xs, ys = zip(*map(xy, column.polygon), strict=True)
            self.solid.append(
                Box(
                    ((max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2),
                    (1, 0),
                    max(xs) - min(xs),
                    max(ys) - min(ys),
                )
            )
        self.windows: list[Box] = []
        self.doors: list[Door] = []
        self.access: list[Box] = []
        self.swings: list[SwingArc] = []
        for o in plan.openings:
            wall = walls.get(o.wall_id)
            if wall is None or wall.a == wall.b:
                continue
            u = unit(sub(xy(wall.b), xy(wall.a)))
            c = add(xy(wall.a), scale(u, o.offset + o.width / 2))
            if o.type == "window":
                # Window front: 800 mm deep on both sides; only tall items are excluded.
                self.windows.append(Box(c, u, o.width, wall.thickness + 1600))
                continue
            self.doors.append(Door(c, u, wall.thickness))
            # Door landing, both sides. Capped for wide sliding doors, where furniture may
            # stand in front of a fixed panel.
            self.access.append(Box(c, u, min(max(800, o.width), 1600), wall.thickness + 2 * LANDING))
            if o.type == "door":
                if not o.swing:  # unknown swing: keep a full square clear on both sides
                    self.access.append(Box(c, u, o.width, wall.thickness + 2 * o.width))
                    continue
                n = scale(right_normal(u), 1 if o.swing.side == "right" else -1)
                hinge = add(c, scale(u, (-1 if o.swing.hinge == "a" else 1) * o.width / 2))
                face = scale(n, wall.thickness / 2)
                quadrant = Box(add(c, scale(n, (wall.thickness + o.width) / 2)), u, o.width, o.width)
                self.swings.append(SwingArc(quadrant, add(hinge, face), o.width))


class Space:
    def __init__(self, room: Room, site: Site):
        self.type = room.type
        self.poly = canonical_polygon(list(map(xy, room.polygon)))
        self.valid = len(self.poly) >= 3 and is_simple_polygon(self.poly)
        self.boundary = [segment(a, b) for a, b in edges(self.poly) if a != b]
        xs, ys = zip(*self.poly, strict=True)
        self.lo: P = (min(xs), min(ys))
        self.hi: P = (max(xs), max(ys))
        mid: P = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
        bounds = Box(mid, (1, 0), max(xs) - min(xs), max(ys) - min(ys))
        # The bounding-box centre may lie outside an L-shaped room: use the widest interior row.
        self.center = mid if point_in_polygon(mid, self.poly) else self._interior_point()
        self.solid = [b for b in site.solid if b.overlaps(bounds.grow(10))]
        # Some imported outlines follow centrelines. Snap to the room-side face there too.
        self.inset: dict[Box, float] = {}
        for edge in self.boundary:
            self.inset[edge] = max(
                (
                    dot(sub(w.c, edge.c), edge.v) + w.d / 2
                    for w in site.walls
                    if abs(dot(w.u, edge.u)) > 0.99999 and edge.overlaps(w)
                ),
                default=0,
            )
        self.access = [b for b in site.access if b.overlaps(bounds)]
        self.swings = [arc for arc in site.swings if arc.quadrant.overlaps(bounds)]
        self.windows = [b for b in site.windows if b.overlaps(bounds.grow(10))]
        # Doors whose landing falls inside this room.
        self.landings: list[P] = []
        self.doors: list[P] = []
        for door in site.doors:
            n = right_normal(door.u)
            for s in (1, -1):
                p = add(door.c, scale(n, s * (door.thickness / 2 + 450)))
                if point_in_polygon(p, self.poly):
                    self.landings.append(p)
                    self.doors.append(door.c)
                    break
        self.cells: dict[Cell, P] = {}
        self.blocked: set[Cell] = set()
        if self.valid:
            self._build_grid()

    def _interior_point(self) -> P:
        best, best_len = self.lo, -1.0
        for k in range(1, 20):
            y = self.lo[1] + (self.hi[1] - self.lo[1]) * k / 20
            xs = sorted(
                a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
                for a, b in edges(self.poly)
                if (a[1] > y) != (b[1] > y)
            )
            for x0, x1 in zip(xs[::2], xs[1::2], strict=False):
                if x1 - x0 > best_len:
                    best, best_len = ((x0 + x1) / 2, y), x1 - x0
        return best

    # --- circulation grid -------------------------------------------------
    def _build_grid(self) -> None:
        x0, y0 = self.lo
        nx = int((self.hi[0] - x0) // GRID) + 1
        ny = int((self.hi[1] - y0) // GRID) + 1
        if nx * ny > MAX_CELLS:  # huge areas: skip the path check rather than stall
            return
        walls = [w.grow(WALL_HALF) for w in self.solid]
        boundary = list(edges(self.poly))
        for i in range(nx):
            for j in range(ny):
                p = (x0 + (i + 0.5) * GRID, y0 + (j + 0.5) * GRID)
                if not point_in_polygon(p, self.poly):
                    continue
                if any(seg_dist(p, a, b) < WALL_HALF for a, b in boundary):
                    continue
                if any(w.contains(p) for w in walls):
                    continue
                self.cells[(i, j)] = p

    def _cell(self, p: P) -> Cell:
        return int((p[0] - self.lo[0]) // GRID), int((p[1] - self.lo[1]) // GRID)

    def covered(self, box: Box, pad: float = PATH_HALF) -> set[Cell]:
        """Grid cells a walking person's centre cannot enter next to this box."""
        if not self.cells:
            return set()
        rx, ry = box.radius((1, 0)) + pad, box.radius((0, 1)) + pad
        i0, j0 = self._cell((box.c[0] - rx, box.c[1] - ry))
        i1, j1 = self._cell((box.c[0] + rx, box.c[1] + ry))
        return {
            (i, j)
            for i in range(i0, i1 + 1)
            for j in range(j0, j1 + 1)
            if (i, j) in self.cells and box.contains(self.cells[(i, j)], pad)
        }

    def _near(self, p: P, free: set[Cell], radius: float) -> set[Cell]:
        i, j = self._cell(p)
        k = int(radius // GRID) + 1
        return {
            (a, b)
            for a in range(i - k, i + k + 1)
            for b in range(j - k, j + k + 1)
            if (a, b) in free and dist(self.cells[(a, b)], p) <= radius
        }

    @staticmethod
    def _flood(free: set[Cell], start: set[Cell]) -> set[Cell]:
        seen = set(start)
        todo = deque(start)
        while todo:
            i, j = todo.popleft()
            for n in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
                if n in free and n not in seen:
                    seen.add(n)
                    todo.append(n)
        return seen

    def landing_groups(self) -> list[tuple[set[Cell], int]]:
        """(cells near a door landing, component id in the room before new furniture)."""
        free = set(self.cells) - self.blocked
        comps: list[set[Cell]] = []
        groups = []
        for p in self.landings:
            near = self._near(p, free, 450)
            if not near:
                continue  # already blocked by kept furniture: not ours to fix
            idx = next((k for k, comp in enumerate(comps) if comp & near), None)
            if idx is None:
                comps.append(self._flood(free, near))
                idx = len(comps) - 1
            groups.append((near, idx))
        return groups

    def walkable(
        self, extra: set[Cell], landings: list[tuple[set[Cell], int]], points: list[list[P]]
    ) -> bool:
        if not self.cells or not landings:
            return True
        free = set(self.cells) - self.blocked - extra
        regions: list[set[Cell]] = []
        region_of: dict[int, int] = {}
        for near, comp in landings:
            start = near & free
            if not start:
                return False  # door landing blocked
            idx = next((k for k, r in enumerate(regions) if r & start), None)
            if idx is None:
                regions.append(self._flood(free, start))
                idx = len(regions) - 1
            if region_of.setdefault(comp, idx) != idx:
                return False  # two doors that were connected are now cut apart
        reach = set().union(*regions)
        return all(any(self._near(p, reach, 250) for p in group) for group in points)

    # --- hard constraints --------------------------------------------------
    def fits(self, box: Box, clear: Box, item: CatalogItem) -> bool:
        # A rectangle with an interior centre and no boundary segment through its interior is
        # contained, also across the reentrant corner of an L-shaped room.
        for b in (clear, box):
            if not point_in_polygon(b.c, self.poly) or any(b.overlaps(e) for e in self.boundary):
                return False
        if any(clear.overlaps(b) for b in self.solid) or any(box.overlaps(b) for b in self.access):
            return False
        if any(arc.hits(box) for arc in self.swings):
            return False
        tall = item.height_mm >= TALL_MM or item.category == "wardrobe"
        return not (tall and any(box.overlaps(b) for b in self.windows))

    # --- candidate generation ---------------------------------------------
    def candidates(
        self, item: CatalogItem, intent: Intent, seed: int, anchors: dict[str, Box]
    ) -> Iterator[tuple[P, P]]:
        w, d = item.width_mm, item.depth_mm
        if intent.anchor == "around_table":
            table = anchors.get("table")
            if not table:
                return
            # Seat pairs along the long edges of compact four-person tables.
            offsets = (0, -w - 40, w + 40) if table.w >= 3 * w + 80 else (-table.w / 4, table.w / 4, 0)
            for offset in offsets:
                for direction in (1, -1):
                    if abs(offset) + w / 2 <= table.w / 2:
                        pos = add(table.c, scale(table.u, offset))
                        yield (
                            add(pos, scale(table.v, direction * ((table.d + d) / 2 + 50))),
                            scale(table.u, -direction),
                        )
            for direction in (1, -1):
                yield (
                    add(table.c, scale(table.u, direction * ((table.w + d) / 2 + 50))),
                    scale(table.v, direction),
                )
            return
        if intent.anchor in ("beside_bed", "beside_sofa"):
            host = anchors.get("bed" if intent.anchor == "beside_bed" else "sofa")
            if not host:
                return
            if item.category == "coffee":
                # Keep a clear path between the sofa and the coffee table.
                yield add(host.c, scale(host.v, (host.d + d) / 2 + 800)), host.u
                return
            back = add(host.c, scale(host.v, -host.d / 2))
            for s in (1, -1) if seed != 1 else (-1, 1):
                side = add(back, scale(host.u, s * (host.w / 2 + w / 2 + 30)))
                yield add(side, scale(host.v, d / 2)), host.u
            return
        if intent.anchor == "center" and item.category not in ("bed", "wardrobe", "desk"):
            shifts = [(0, 0), (-600, 0), (600, 0), (0, -600), (0, 600), (-1200, 0), (1200, 0)]
            if seed == 2:
                shifts.reverse()
            for dx, dy in shifts:
                for rot in [seed * 90, seed * 90 + 90]:
                    yield add(self.center, (dx, dy)), axis(rot)
        margin = w / 2 + (602 if item.category == "bed" else 2)
        walls = [wall for wall in self.boundary if wall.w >= 2 * margin]

        def rank(wall: Box) -> float:
            if intent.anchor == "near_window" and self.windows:
                return min(dist(win.c, wall.c) for win in self.windows)
            if intent.anchor == "opposite_door" and self.doors:
                return -min(dist(p, wall.c) for p in self.doors)
            return -wall.w

        walls.sort(key=rank)
        # Variants try the bed / sofa on a different wall first.
        if walls and item.category in ("bed", "sofa"):
            shift = seed % len(walls)
            walls = walls[shift:] + walls[:shift]
        for wall in walls[:8]:
            span = wall.w / 2 - margin
            offsets = [0, -1, 1, -0.5, 0.5, -0.25, 0.25, -0.75, 0.75]
            if intent.anchor == "corner" or seed == 2:
                offsets = [-1, 1, 0, *offsets[3:]]
            for t in offsets:
                back = add(wall.c, scale(wall.u, t * span))
                yield add(back, scale(wall.v, self.inset[wall] + d / 2 + 2)), wall.u
        # A sofa or table may also float away from the walls in an open-plan area.
        if item.category in ("sofa", "table"):
            for dx, dy in [(0, 0), (900, 0), (-900, 0), (0, 900), (0, -900)]:
                for rot in (0, 90, 180, 270):
                    yield add(self.center, (dx, dy)), axis((rot + seed * 90) % 360)


# --- variant themes -------------------------------------------------------

THEMES = [
    ("標準配置", "床頭與沙發靠牆、書桌靠窗，依需求配置主要家具。"),
    ("收納加強", "床與沙發換一面牆擺放，並增加書櫃與收納櫃。"),
    ("開闊空間", "只保留必要家具並靠向牆角，留出較大的活動空間。"),
]
STORAGE_ROOMS = {"bedroom", "master_bedroom", "study", "living", "other"}


def themed(rooms: list[RoomIntents], seed: int, ctx: Context, types: dict[str, str]) -> list[RoomIntents]:
    """v1 = intents as proposed; v2 = more storage; v3 = essentials only (more open floor)."""
    if seed == 0:
        return rooms
    out = []
    for room in rooms:
        kind = types.get(room.roomId, "other")
        items = list(room.items)
        cats = [ctx.catalog[i.catalogId].category for i in items]
        if seed == 1 and items and kind in STORAGE_ROOMS:
            if "bookcase" in ctx.catalog and cats.count("shelf") < 2:
                items.append(Intent(catalogId="bookcase", anchor="corner"))
            if "storage" in ctx.catalog and kind != "living":
                items.append(Intent(catalogId="storage", anchor="against_longest_wall"))
        if seed == 2:
            kept, nightstand = [], False
            for intent, cat in zip(items, cats, strict=True):
                if cat in ("shelf", "coffee", "tv", "sideboard", "office") and kind not in (
                    "study",
                    "storage",
                ):
                    continue
                if cat == "chair" and intent.anchor != "around_table":
                    continue
                if intent.anchor == "beside_sofa":
                    continue
                if intent.anchor == "beside_bed":
                    if nightstand:
                        continue
                    nightstand = True
                kept.append(intent)
            items = kept
        out.append(RoomIntents(roomId=room.roomId, items=items[:16]))
    return out


# --- solver -----------------------------------------------------------------

TABLE_LOOKAHEAD = 8  # feasible table spots tried for the chairs that follow


@dataclass
class Placement:
    item: CatalogItem
    box: Box
    clear: Box
    cover: set[Cell]
    points: list[list[P]]
    anchor: str


class RoomSolver:
    """Greedy placement inside one room with all hard constraints."""

    def __init__(self, space: Space, obstacles: list[Box], placed: list[tuple[Box, Box]], seed: int):
        self.space, self.obstacles, self.seed = space, obstacles, seed
        self.placed = placed  # shared across rooms: (footprint, clearance zone)
        self.anchors: dict[str, Box] = {}
        self.needs: list[list[P]] = []
        for b in obstacles:
            space.blocked |= space.covered(b)
        self.landings = space.landing_groups()

    def options(self, item: CatalogItem, intent: Intent) -> Iterator[Placement]:
        space = self.space
        host = self.anchors.get("bed") if intent.anchor == "beside_bed" else None
        for center, u in islice(space.candidates(item, intent, self.seed, self.anchors), MAX_CANDIDATES):
            box = Box((round(center[0]), round(center[1])), u, item.width_mm, item.depth_mm)
            clear = box.clearance(item.category)
            if not space.fits(box, clear, item) or any(clear.overlaps(b) for b in self.obstacles):
                continue
            # A nightstand may sit in its bed's side clearance, never on the bed.
            if any(
                box.overlaps(other if other is host else zone) or clear.overlaps(other)
                for other, zone in self.placed
            ):
                continue
            points = box.access_points(item.category, intent.anchor)
            cover = space.covered(box)
            if space.walkable(cover, self.landings, self.needs + points):
                yield Placement(item, box, clear, cover, points, intent.anchor)

    def commit(self, p: Placement) -> None:
        self.space.blocked |= p.cover
        self.needs += p.points
        self.placed.append((p.box, p.clear))
        if p.anchor not in ("beside_sofa", "around_table", "beside_bed"):
            self.anchors.setdefault(p.item.category, p.box)

    def state(self):
        return set(self.space.blocked), list(self.needs), len(self.placed), dict(self.anchors)

    def restore(self, state) -> None:
        blocked, needs, n, anchors = state
        self.space.blocked, self.needs, self.anchors = blocked, needs, anchors
        del self.placed[n:]

    def place(self, item: CatalogItem, intent: Intent, followers: list[tuple[CatalogItem, Intent]]):
        """First feasible spot; for a table, the spot (of a few) that seats the most chairs."""
        if item.category != "table" or not followers:
            return next(self.options(item, intent), None)
        best, best_seats = None, -1
        for option in islice(self.options(item, intent), TABLE_LOOKAHEAD):
            saved = self.state()
            self.commit(option)
            seats = 0
            for chair, chair_intent in followers:
                spot = next(self.options(chair, chair_intent), None)
                if spot:
                    self.commit(spot)
                    seats += 1
            self.restore(saved)
            if seats > best_seats:
                best, best_seats = option, seats
            if seats == len(followers):
                break
        return best


def solve(plan: PlanV1, ctx: Context, proposal: Proposal) -> list[LayoutVariant]:
    site = Site(plan)
    types = {room.id: room.type for room in ctx.rooms}
    existing = {room.id: occupants(plan, room) for room in ctx.rooms}
    used = {
        i.id
        for group in (plan.rooms, plan.walls, plan.openings, plan.columns, plan.furniture or [])
        for i in group
    }
    variants = []
    for seed, (name, summary) in enumerate(THEMES[: ctx.options.variants]):
        spaces = {room.id: Space(room, site) for room in ctx.rooms}
        result = LayoutVariant(
            id=f"v{seed + 1}",
            name=name,
            summary=summary,
            furniture=[],
            warnings=[],
            per_room=[],
            replaced_ids=[],
        )
        if proposal.fallback:
            result.warnings.append(
                LayoutWarning(code="RULE_FALLBACK", message="AI 回覆格式不符，已改用規則配置。")
            )
        # Furniture in other rooms stays as an obstacle; originals in a replaced room are only
        # removed when at least one new item lands there.
        fixed = {f.id: footprint(f) for f in plan.furniture or []}
        placed: list[tuple[Box, Box]] = []
        for room in themed(proposal.rooms, seed, ctx, types):
            space = spaces[room.roomId]
            remove = existing[room.roomId] if ctx.options.replace_existing else []
            solver = RoomSolver(space, [b for k, b in fixed.items() if k not in remove], placed, seed)
            count = 0
            omitted: list[str] = []
            plan_items = [(ctx.catalog[i.catalogId], i) for i in room.items]
            for n, (item, intent) in enumerate(plan_items):
                followers = []
                for nxt in plan_items[n + 1 :]:
                    if nxt[1].anchor != "around_table":
                        break
                    followers.append(nxt)
                spot = None
                if len(placed) + len(solver.obstacles) < 1000 and space.valid:
                    spot = solver.place(item, intent, followers)
                if spot is None:
                    omitted.append(item.name_zh)
                    continue
                if not count:
                    for old in remove:
                        if fixed.pop(old, None):
                            result.replaced_ids.append(old)
                count += 1
                solver.commit(spot)
                idx = len(placed)
                while (fid := f"layout_{seed}_{idx}") in used:
                    idx += 1
                used.add(fid)
                u = spot.box.u
                result.furniture.append(
                    FurnitureInstance(
                        id=fid,
                        catalog_id=item.id,
                        at=Pt(x=spot.box.c[0], y=spot.box.c[1]),
                        rotation=round(math.degrees(math.atan2(u[1], u[0])) % 360, 3) % 360,
                        label=item.name_zh,
                        size=FurnitureSize(w=spot.box.w, d=spot.box.d, h=item.height_mm),
                        elevation=item.lift_mm,
                    )
                )
            dropped = len(omitted)
            result.per_room.append(RoomCount(room_id=room.roomId, placed=count, dropped=dropped))
            if dropped:
                names = "、".join(dict.fromkeys(omitted))
                result.warnings.append(
                    LayoutWarning(
                        code="ITEM_DROPPED",
                        room_id=room.roomId,
                        message=f"空間不足或會擋住門窗與走道，略過 {dropped} 件家具（{names}）。",
                    )
                )
            elif room.items and not count:
                result.warnings.append(
                    LayoutWarning(
                        code="NO_ITEMS", room_id=room.roomId, message="此空間未安排家具，保留原狀。"
                    )
                )
        result.summary += f"共配置 {len(placed)} 件家具。"
        variants.append(result)
    return variants
