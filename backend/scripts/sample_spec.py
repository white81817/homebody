"""Single hand-written spec of the 2房2廳 sample unit (millimetres, wall axes).

The *expected* plan below (split walls, clear room polygons, opening hosts,
offsets, swings) is computed by hand, NOT by the post-processor under test.

Layout (outer axis 9600 × 8400; exterior 200 mm, partitions 120 mm)::

    x: 0        3600   5400                 9600
    y=0  ┌───W1───┬─W3─┬──────W2──────────┐
         │ 主臥室  │衛浴 │      臥室         │
    3600 ├──┬─D2──┴─D3─┴──D4──┬───────────┤
         D1 │玄關 O1   客廳     │ O2  廚房    │
    5400 │──┘          餐廳     │           │
    7200 ├──────落地窗─────────┴────W4─────┤
         │             陽台                  │
    8400 └───────────────────────────────────┘

Dimension chains are on wall axes and close: 3,600 + 1,800 + 4,200 = 9,600;
3,600 + 3,600 + 1,200 = 8,400; 1,800 + 5,400 + 2,400 = 9,600.
"""

from __future__ import annotations

NAME = "範例 兩房兩廳"
PLAN_ID = "sample-2r2l"
MM_PER_PX = 10.0
MARGIN_PX = 150  # image px of axis origin (0,0)
IMAGE_SIZE = (1260, 1200)
EXT, PART = 200, 120

# Centreline runs as a model would report them (unsplit), mm.
WALL_RUNS = [
    # (a, b, thickness, kind)
    ((0, 0), (9600, 0), EXT, "exterior"),
    ((9600, 0), (9600, 8400), EXT, "exterior"),
    ((0, 8400), (9600, 8400), EXT, "exterior"),
    ((0, 0), (0, 8400), EXT, "exterior"),
    ((0, 7200), (9600, 7200), EXT, "exterior"),
    ((0, 3600), (9600, 3600), PART, "partition"),
    ((3600, 0), (3600, 3600), PART, "partition"),
    ((5400, 0), (5400, 3600), PART, "partition"),
    ((1800, 3600), (1800, 5400), PART, "partition"),
    ((0, 5400), (1800, 5400), PART, "partition"),
    ((7200, 3600), (7200, 7200), PART, "partition"),
]

# Openings: jambs on the host axis; doors with hinge + a point on the swing side.
OPENINGS = [
    dict(type="window", label="W1", a=(1200, 0), b=(3000, 0)),
    dict(type="window", label="W3", a=(4200, 0), b=(4800, 0)),
    dict(type="window", label="W2", a=(6600, 0), b=(8400, 0)),
    dict(type="door", label="D1", a=(0, 3900), b=(0, 4800), hinge=(0, 3900), toward=(450, 4350)),
    dict(type="door", label="D2", a=(2400, 3600), b=(3300, 3600), hinge=(3300, 3600), toward=(2850, 3200)),
    dict(type="door", label="D3", a=(3900, 3600), b=(4700, 3600), hinge=(3900, 3600), toward=(4300, 3200)),
    dict(type="door", label="D4", a=(5700, 3600), b=(6600, 3600), hinge=(5700, 3600), toward=(6150, 3200)),
    dict(type="opening", label=None, a=(1800, 4000), b=(1800, 5200)),
    dict(type="sliding_door", label=None, a=(7200, 4200), b=(7200, 5400)),
    dict(type="sliding_door", label="落地窗", a=(1800, 7200), b=(5400, 7200)),
    dict(type="window", label="W4", a=(7800, 7200), b=(9000, 7200)),
]

# Room labels (name, label anchor). 客廳 and 餐廳 share one open space.
LABELS = [
    ("主臥室", (1800, 1700)),
    ("衛浴", (4500, 1700)),
    ("臥室", (7500, 1700)),
    ("玄關", (1050, 4950)),
    ("客廳", (4600, 6100)),
    ("餐廳", (4600, 4500)),
    ("廚房", (8400, 5300)),
    ("陽台", (4800, 7750)),
]
# Printed 坪 per label (what a developer plan would show).
LABEL_PING = {"客廳": 3.8, "餐廳": 2.6}

DIMENSIONS = [
    # (text, a_mm, b_mm, offset direction, offset px) — a/b are tick stations on the axis grid
    ("3,600", (0, 0), (3600, 0), "top", 65),
    ("1,800", (3600, 0), (5400, 0), "top", 65),
    ("4,200", (5400, 0), (9600, 0), "top", 65),
    ("9,600", (0, 0), (9600, 0), "top", 110),
    ("3,600", (0, 0), (0, 3600), "left", 65),
    ("3,600", (0, 3600), (0, 7200), "left", 65),
    ("1,200", (0, 7200), (0, 8400), "left", 65),
    ("8,400", (0, 0), (0, 8400), "left", 110),
    ("1,800", (0, 8400), (1800, 8400), "bottom", 65),
    ("5,400", (1800, 8400), (7200, 8400), "bottom", 65),
    ("2,400", (7200, 8400), (9600, 8400), "bottom", 65),
]

# ---------------------------------------------------------------------------
# Expected result, by hand.
# Walls split at every junction, a < b. Ids follow the sort (a.y, a.x, b.y, b.x).
_E, _P = ("exterior", EXT), ("partition", PART)
EXPECTED_WALLS = [
    ((0, 0), (3600, 0), _E),
    ((3600, 0), (5400, 0), _E),
    ((5400, 0), (9600, 0), _E),
    ((0, 0), (0, 3600), _E),
    ((3600, 0), (3600, 3600), _P),
    ((5400, 0), (5400, 3600), _P),
    ((9600, 0), (9600, 3600), _E),
    ((0, 3600), (1800, 3600), _P),
    ((1800, 3600), (3600, 3600), _P),
    ((3600, 3600), (5400, 3600), _P),
    ((5400, 3600), (7200, 3600), _P),
    ((7200, 3600), (9600, 3600), _P),
    ((0, 3600), (0, 5400), _E),
    ((1800, 3600), (1800, 5400), _P),
    ((7200, 3600), (7200, 7200), _P),
    ((9600, 3600), (9600, 7200), _E),
    ((0, 5400), (1800, 5400), _P),
    ((0, 5400), (0, 7200), _E),
    ((0, 7200), (7200, 7200), _E),
    ((7200, 7200), (9600, 7200), _E),
    ((0, 7200), (0, 8400), _E),
    ((9600, 7200), (9600, 8400), _E),
    ((0, 8400), (9600, 8400), _E),
]

# (label, type, host wall (a, b), offset, width, height, sill, swing)
EXPECTED_OPENINGS = [
    ("W1", "window", ((0, 0), (3600, 0)), 1200, 1800, 1400, 900, None),
    ("W3", "window", ((3600, 0), (5400, 0)), 600, 600, 1400, 900, None),
    ("W2", "window", ((5400, 0), (9600, 0)), 1200, 1800, 1400, 900, None),
    ("D2", "door", ((1800, 3600), (3600, 3600)), 600, 900, 2100, 0, ("b", "left")),
    ("D3", "door", ((3600, 3600), (5400, 3600)), 300, 800, 2100, 0, ("a", "left")),
    ("D4", "door", ((5400, 3600), (7200, 3600)), 300, 900, 2100, 0, ("a", "left")),
    ("D1", "door", ((0, 3600), (0, 5400)), 300, 900, 2100, 0, ("a", "left")),
    (None, "opening", ((1800, 3600), (1800, 5400)), 400, 1200, 2100, 0, None),
    (None, "sliding_door", ((7200, 3600), (7200, 7200)), 600, 1200, 2100, 0, None),
    ("落地窗", "sliding_door", ((0, 7200), (7200, 7200)), 1800, 3600, 2100, 0, None),
    ("W4", "window", ((7200, 7200), (9600, 7200)), 600, 1200, 1400, 900, None),
]

# Clear (inside-face) polygons by hand: axis ± half thickness (100 / 60).
EXPECTED_ROOMS = [
    ("主臥室", "master_bedroom", [(100, 100), (3540, 100), (3540, 3540), (100, 3540)]),
    ("衛浴", "bathroom", [(3660, 100), (5340, 100), (5340, 3540), (3660, 3540)]),
    ("臥室", "bedroom", [(5460, 100), (9500, 100), (9500, 3540), (5460, 3540)]),
    ("玄關", "entrance", [(100, 3660), (1740, 3660), (1740, 5340), (100, 5340)]),
    (
        "客廳/餐廳",
        "living",
        [(1860, 3660), (7140, 3660), (7140, 7100), (100, 7100), (100, 5460), (1860, 5460)],
    ),
    ("廚房", "kitchen", [(7260, 3660), (9500, 3660), (9500, 7100), (7260, 7100)]),
    ("陽台", "balcony", [(100, 7300), (9500, 7300), (9500, 8300), (100, 8300)]),
]


def to_px(p: tuple[float, float]) -> tuple[float, float]:
    return (MARGIN_PX + p[0] / MM_PER_PX, MARGIN_PX + p[1] / MM_PER_PX)


def shoelace(poly: list[tuple[int, int]]) -> float:
    s = 0.0
    for i in range(len(poly)):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % len(poly)]
        s += x1 * y2 - x2 * y1
    return s / 2


def label_ping() -> dict[str, float]:
    """坪 printed under each label: clear area of the room, 0.1 坪 precision."""
    out = dict(LABEL_PING)
    for name, _, poly in EXPECTED_ROOMS:
        if "/" not in name:
            out[name] = round(shoelace(poly) / 1e6 / 3.3058, 1)
    return out
