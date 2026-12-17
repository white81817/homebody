"""Offline sanity report: mock AI 自動配置 on the bundled sample plan(s).

Usage: .venv/bin/python scripts/autolayout_report.py [plan.json ...]

Independently re-checks every variant (corner containment + no room vertex inside a
footprint, pairwise overlaps, walls, sampled door-swing arcs, window fronts for tall
items) and prints a per-room summary. Exit status 1 on any violation. No network.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pydantic import TypeAdapter

from app.api.models import LayoutRequest
from app.catalog import SEED, CatalogItem
from app.plan.autolayout import solve
from app.plan.schema import PlanV1
from app.vision.layout import Proposal, context, rules

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
OPTIONS = {
    "household": "family_kids",
    "style": "nordic",
    "needs": {"wfhDesk": True, "diningSeats": 4, "storage": "normal", "kidsRoom": True},
}


def corners(cx, cy, rot, w, d):
    ux, uy = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    vx, vy = -uy, ux
    return [
        (cx + a * ux * w / 2 + b * vx * d / 2, cy + a * uy * w / 2 + b * vy * d / 2)
        for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))
    ]


def inside(p, poly):
    x, y = p
    hit = False
    for i, (ax, ay) in enumerate(poly):
        bx, by = poly[(i + 1) % len(poly)]
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            hit = not hit
    return hit


def on_edge(p, poly, eps=3.0):
    for i, a in enumerate(poly):
        b = poly[(i + 1) % len(poly)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        t = max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy or 1)))
        if math.hypot(a[0] + t * dx - p[0], a[1] + t * dy - p[1]) <= eps:
            return True
    return False


def sat(p, q, shrink=1.0):
    axes = []
    for poly in (p, q):
        for i in range(2):
            ex, ey = poly[i + 1][0] - poly[i][0], poly[i + 1][1] - poly[i][1]
            n = math.hypot(ex, ey) or 1
            axes.append((-ey / n, ex / n))
    for ax, ay in axes:
        pa = [x * ax + y * ay for x, y in p]
        qa = [x * ax + y * ay for x, y in q]
        if max(pa) <= min(qa) + shrink or max(qa) <= min(pa) + shrink:
            return False
    return True


def contains(box, pt):
    return inside(pt, box) and not on_edge(pt, box, 1)


def check(plan: PlanV1) -> int:
    catalog = TypeAdapter(list[CatalogItem]).validate_json(SEED.read_bytes())
    ctx = context(plan, LayoutRequest.model_validate(OPTIONS), plan.rooms, catalog)
    variants = solve(plan, ctx, Proposal(rules(ctx)))
    walls = {w.id: w for w in plan.walls}
    wall_boxes = []
    for w in plan.walls:
        length = math.hypot(w.b.x - w.a.x, w.b.y - w.a.y)
        rot = math.degrees(math.atan2(w.b.y - w.a.y, w.b.x - w.a.x))
        wall_boxes.append(corners((w.a.x + w.b.x) / 2, (w.a.y + w.b.y) / 2, rot, length, w.thickness))
    arcs, fronts = [], []
    for o in plan.openings:
        w = walls[o.wall_id]
        length = math.hypot(w.b.x - w.a.x, w.b.y - w.a.y)
        ux, uy = (w.b.x - w.a.x) / length, (w.b.y - w.a.y) / length
        nx, ny = -uy, ux
        p0 = (w.a.x + ux * o.offset, w.a.y + uy * o.offset)
        p1 = (p0[0] + ux * o.width, p0[1] + uy * o.width)
        if o.type == "window":
            mid = ((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2)
            rot = math.degrees(math.atan2(uy, ux))
            fronts.append(corners(*mid, rot, o.width, w.thickness + 1000))
        if o.type == "door" and o.swing:
            hinge, free = (p0, p1) if o.swing.hinge == "a" else (p1, p0)
            s = 1 if o.swing.side == "right" else -1
            face = (s * nx * w.thickness / 2, s * ny * w.thickness / 2)  # leaf hinges at the face
            hinge = (hinge[0] + face[0], hinge[1] + face[1])
            free = (free[0] + face[0], free[1] + face[1])
            pts = []
            for k in range(0, 91, 5):
                for r in range(50, int(o.width) + 1, 50):
                    a = math.radians(k)
                    fx, fy = free[0] - hinge[0], free[1] - hinge[1]
                    fx, fy = fx / o.width * r, fy / o.width * r
                    pts.append(
                        (
                            hinge[0] + fx * math.cos(a) + s * nx * r * math.sin(a),
                            hinge[1] + fy * math.cos(a) + s * ny * r * math.sin(a),
                        )
                    )
            arcs.append((o.id, pts))
    bad = 0
    names = {r.id: r.name for r in plan.rooms}
    for v in variants:
        print(f"\n== {v.id} {v.name}: {v.summary}")
        boxes = []
        for f in v.furniture:
            box = corners(f.at.x, f.at.y, f.rotation, f.size.w, f.size.d)
            room = next(
                (r for r in plan.rooms if inside((f.at.x, f.at.y), [(p.x, p.y) for p in r.polygon])), None
            )
            problems = []
            if room is None:
                problems.append("centre outside rooms")
            else:
                poly = [(p.x, p.y) for p in room.polygon]
                if not all(inside(c, poly) or on_edge(c, poly) for c in box):
                    problems.append("corner outside room")
                if any(contains(box, p) for p in poly):
                    problems.append("room vertex inside footprint")
            if any(sat(box, wb) for wb in wall_boxes):
                problems.append("overlaps wall")
            for oid, pts in arcs:
                if any(contains(box, p) for p in pts):
                    problems.append(f"in door swing {oid}")
            item = ctx.catalog[f.catalog_id]
            if (item.height_mm >= 1200 or item.category == "wardrobe") and any(sat(box, fb) for fb in fronts):
                problems.append("tall item in front of window")
            for other, ob in boxes:
                if sat(box, ob):
                    problems.append(f"overlaps {other}")
            boxes.append((f.id, box))
            if problems:
                bad += 1
                print(f"  !! {f.id} {f.label}: {', '.join(problems)}")
        by_room = {c.room_id: c for c in v.per_room}
        for rid, c in by_room.items():
            items = [
                f"{f.label}@{round(f.rotation)}°"
                for f in v.furniture
                if inside(
                    (f.at.x, f.at.y),
                    [(p.x, p.y) for p in next(r for r in plan.rooms if r.id == rid).polygon],
                )
            ]
            print(f"  {names[rid]:<8} placed={c.placed} dropped={c.dropped}  {'、'.join(items)}")
        for w in v.warnings:
            print(f"  ⚠ {names.get(w.room_id or '', '')} {w.code}: {w.message}")
    return bad


def main(paths: list[str]) -> int:
    bad = 0
    for path in paths or [str(FIXTURES / "sample_2r2l.expected.json")]:
        plan = PlanV1.model_validate_json(Path(path).read_text())
        if plan.source:
            plan.source.scale_method = "user_area"
        print(f"# {Path(path).name}: {len(plan.rooms)} rooms")
        bad += check(plan)
    print(f"\nviolations: {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
