"""Compare astra_model.json with backend/fixtures/sample_2r2l.expected.json.

    python3 -I docs/astra-test/compare.py   (from the repo root; stdlib only)

Astra reports rooms on wall centrelines. The expected plan stores clear interior
polygons, so each Astra room edge is moved inward by half the thickness of the
Astra wall it lies on (no wall → no offset: the 客廳/餐廳 split is virtual).
Areas and IoU are computed on a 10 mm raster, which is exact for this
rectilinear plan.
"""

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
astra = json.loads((ROOT / "docs/astra-test/astra_model.json").read_text("utf8"))
expected = json.loads((ROOT / "backend/fixtures/sample_2r2l.expected.json").read_text("utf8"))
CELL = 10


def wall_half(a, b, walls):
    """Half thickness of the Astra wall that the axis edge a→b lies on (0 if none)."""
    for w in walls:
        (x1, y1), (x2, y2) = w["start_mm"], w["end_mm"]
        if a[0] == b[0] == x1 == x2 and min(y1, y2) <= min(a[1], b[1]) and max(a[1], b[1]) <= max(y1, y2):
            return w["thickness_mm"] / 2
        if a[1] == b[1] == y1 == y2 and min(x1, x2) <= min(a[0], b[0]) and max(a[0], b[0]) <= max(x1, x2):
            return w["thickness_mm"] / 2
    return 0


def clear_rect(poly, walls):
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    return (
        x0 + wall_half((x0, y0), (x0, y1), walls),
        x1 - wall_half((x1, y0), (x1, y1), walls),
        y0 + wall_half((x0, y0), (x1, y0), walls),
        y1 - wall_half((x0, y1), (x1, y1), walls),
    )


def raster_rect(r):
    x0, x1, y0, y1 = (round(v / CELL) for v in r)
    return {(i, j) for i in range(x0, x1) for j in range(y0, y1)}


def raster_poly(poly):
    """Cells whose centre is inside a rectilinear polygon (even-odd rule)."""
    pts = [(p["x"], p["y"]) for p in poly]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    cells = set()
    for j in range(int(min(ys)) // CELL, int(max(ys)) // CELL + 1):
        cy = (j + 0.5) * CELL
        for i in range(int(min(xs)) // CELL, int(max(xs)) // CELL + 1):
            cx = (i + 0.5) * CELL
            inside = False
            for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1]):
                if (ay > cy) != (by > cy) and cx < ax + (cy - ay) * (bx - ax) / (by - ay):
                    inside = not inside
            if inside:
                cells.add((i, j))
    return cells


def m2(cells):
    return len(cells) * CELL * CELL / 1e6


PING = 3.305785  # m² per 坪
walls = astra["walls"]
exp_rooms = {r["name"]: r for r in expected["rooms"]}
rows = []
astra_cells = {}
for r in astra["rooms"]:
    rect = clear_rect(r["polygon_mm"], walls)
    astra_cells[r["name"]] = raster_rect(rect)
    rows.append((r["name"], r["width_mm"], r["depth_mm"], rect[1] - rect[0], rect[3] - rect[2], r))

print("## Rooms (Astra centreline → clear, vs expected clear)\n")
print("| Room | Astra axis W×D | Astra → clear W×D | Expected clear W×D | Δ W / Δ D | Clear area Astra / expected (m²) | IoU |")
print("|---|---|---|---|---|---|---|")
merged = {"客廳": "客廳/餐廳", "餐廳": "客廳/餐廳"}
for name, aw, ad, cw, cd, r in rows:
    e = exp_rooms.get(name) or exp_rooms[merged[name]]
    xs = [p["x"] for p in e["polygon"]]
    ys = [p["y"] for p in e["polygon"]]
    ew, ed = max(xs) - min(xs), max(ys) - min(ys)
    ec = raster_poly(e["polygon"])
    a = astra_cells[name]
    iou = len(a & ec) / len(a | ec)
    rect = len(e["polygon"]) == 4
    print(
        f"| {name} | {aw}×{ad} | {cw:.0f}×{cd:.0f} | "
        + (f"{ew}×{ed} | {cw - ew:+.0f} / {cd - ed:+.0f}" if rect else f"(L-shape {e['name']}) | —")
        + f" | {m2(a):.2f} / {m2(ec):.2f} | {iou:.3f} |"
    )

union = astra_cells["客廳"] | astra_cells["餐廳"]
ec = raster_poly(exp_rooms["客廳/餐廳"]["polygon"])
print(
    f"| 客廳 ∪ 餐廳 | — | — | L-shape | — | {m2(union):.2f} / {m2(ec):.2f} | {len(union & ec) / len(union | ec):.3f} |"
)

total_a = set().union(*astra_cells.values())
total_e = set().union(*(raster_poly(r["polygon"]) for r in expected["rooms"]))
print(f"\nTotal clear floor: Astra {m2(total_a):.2f} m², expected {m2(total_e):.2f} m², IoU {len(total_a & total_e) / len(total_a | total_e):.4f}")

print("\n## Printed 坪 vs clear area\n")
for name, *_ , r in rows:
    print(f"- {name}: printed {r['approx_ping_printed']} 坪, Astra clear {m2(astra_cells[name]) / PING:.2f} 坪")

# --- openings --------------------------------------------------------------
print("\n## Openings (jamb centre on wall axis)\n")
aw = {w["id"]: w for w in walls}


def astra_jambs(o):
    w = aw[o["wall"]]
    (x1, y1), (x2, y2) = w["start_mm"], w["end_mm"]
    L = math.hypot(x2 - x1, y2 - y1)
    ux, uy = (x2 - x1) / L, (y2 - y1) / L
    a = (x1 + ux * o["offset_mm"], y1 + uy * o["offset_mm"])
    return a, (a[0] + ux * o["width_mm"], a[1] + uy * o["width_mm"])


ew = {w["id"]: w for w in expected["walls"]}


def exp_jambs(o):
    w = ew[o["wallId"]]
    x1, y1, x2, y2 = w["a"]["x"], w["a"]["y"], w["b"]["x"], w["b"]["y"]
    L = math.hypot(x2 - x1, y2 - y1)
    ux, uy = (x2 - x1) / L, (y2 - y1) / L
    a = (x1 + ux * o["offset"], y1 + uy * o["offset"])
    return a, (a[0] + ux * o["width"], a[1] + uy * o["width"])


TYPE = {"passage": "opening"}
print("| Astra | Expected | Type (A / E) | Jambs Astra | Jambs expected | Max jamb error (mm) | Height A / E | Sill A / E |")
print("|---|---|---|---|---|---|---|---|")
unmatched = list(expected["openings"])
worst = 0
for o in astra["openings"]:
    ja = astra_jambs(o)
    ca = ((ja[0][0] + ja[1][0]) / 2, (ja[0][1] + ja[1][1]) / 2)
    best = min(
        unmatched,
        key=lambda e: math.dist(ca, tuple((p + q) / 2 for p, q in zip(*exp_jambs(e)))),
    )
    unmatched.remove(best)
    je = exp_jambs(best)
    err = max(min(math.dist(ja[0], je[0]) + math.dist(ja[1], je[1]), math.dist(ja[0], je[1]) + math.dist(ja[1], je[0])), 0)
    worst = max(worst, err)
    t = TYPE.get(o["type"], o["type"])
    fmt = lambda j: f"({j[0][0]:.0f},{j[0][1]:.0f})–({j[1][0]:.0f},{j[1][1]:.0f})"
    print(
        f"| {o['id']} | {best['id']} {best.get('label') or ''} | {t}{'' if t == best['type'] else ' ≠ ' + best['type']} | "
        f"{fmt(ja)} | {fmt(je)} | {err:.0f} | {o['height_mm']} / {best['height']} | {o['sill_mm']} / {best['sill']} |"
    )
print(f"\nOpenings: Astra {len(astra['openings'])}, expected {len(expected['openings'])}, unmatched expected {len(unmatched)}, worst summed jamb error {worst:.0f} mm")
print(f"Overall axis: Astra {astra['overall_mm']}, expected 9600×8400 (dimension chains)")
print(f"Walls: Astra {len(walls)} runs (unsplit), expected {len(expected['walls'])} split segments")
sys.exit(0)
