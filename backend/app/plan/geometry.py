"""Small 2D helpers (plan coordinates, y-down)."""

from __future__ import annotations

import math
from collections.abc import Sequence

P = tuple[float, float]


def sub(a: P, b: P) -> P:
    return (a[0] - b[0], a[1] - b[1])


def add(a: P, b: P) -> P:
    return (a[0] + b[0], a[1] + b[1])


def scale(a: P, k: float) -> P:
    return (a[0] * k, a[1] * k)


def dot(a: P, b: P) -> float:
    return a[0] * b[0] + a[1] * b[1]


def cross(a: P, b: P) -> float:
    return a[0] * b[1] - a[1] * b[0]


def length(a: P) -> float:
    return math.hypot(a[0], a[1])


def dist(a: P, b: P) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def unit(a: P) -> P:
    n = length(a)
    return (a[0] / n, a[1] / n)


def right_normal(d: P) -> P:
    """Normal pointing to the *right* of direction d in y-down plan view."""
    return (-d[1], d[0])


def signed_area(poly: Sequence[P]) -> float:
    """Shoelace area. Positive = clockwise on screen (y-down)."""
    s = 0.0
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return s / 2.0


def line_intersection(p: P, d: P, q: P, e: P) -> P | None:
    """Intersection of lines p + t·d and q + s·e (None if parallel)."""
    den = cross(d, e)
    if abs(den) < 1e-12:
        return None
    t = cross(sub(q, p), e) / den
    return (p[0] + d[0] * t, p[1] + d[1] * t)


def segment_intersection(a: P, b: P, c: P, d: P, eps: float = 1e-6) -> P | None:
    """Intersection point of closed segments ab and cd (None if none / collinear)."""
    r = sub(b, a)
    s = sub(d, c)
    den = cross(r, s)
    if abs(den) < 1e-12:
        return None
    t = cross(sub(c, a), s) / den
    u = cross(sub(c, a), r) / den
    if -eps <= t <= 1 + eps and -eps <= u <= 1 + eps:
        return (a[0] + r[0] * t, a[1] + r[1] * t)
    return None


def _segments_cross(a: P, b: P, c: P, d: P) -> bool:
    """Proper or touching intersection test (used for simplicity checks)."""

    def orient(p: P, q: P, r: P) -> float:
        return cross(sub(q, p), sub(r, p))

    def on_seg(p: P, q: P, r: P) -> bool:
        return (
            min(p[0], r[0]) - 1e-9 <= q[0] <= max(p[0], r[0]) + 1e-9
            and min(p[1], r[1]) - 1e-9 <= q[1] <= max(p[1], r[1]) + 1e-9
        )

    o1, o2, o3, o4 = orient(a, b, c), orient(a, b, d), orient(c, d, a), orient(c, d, b)
    if ((o1 > 0 and o2 < 0) or (o1 < 0 and o2 > 0)) and ((o3 > 0 and o4 < 0) or (o3 < 0 and o4 > 0)):
        return True
    if abs(o1) < 1e-9 and on_seg(a, c, b):
        return True
    if abs(o2) < 1e-9 and on_seg(a, d, b):
        return True
    if abs(o3) < 1e-9 and on_seg(c, a, d):
        return True
    return abs(o4) < 1e-9 and on_seg(c, b, d)


def is_simple_polygon(poly: Sequence[P]) -> bool:
    """True if no two non-adjacent edges touch and no edge has zero length."""
    n = len(poly)
    if n < 3:
        return False
    for i in range(n):
        if dist(poly[i], poly[(i + 1) % n]) < 1e-9:
            return False
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        for j in range(i + 1, n):
            if j == i or (j + 1) % n == i or (i + 1) % n == j:
                continue
            c, d = poly[j], poly[(j + 1) % n]
            if _segments_cross(a, b, c, d):
                return False
    return True


def point_in_polygon(pt: P, poly: Sequence[P]) -> bool:
    x, y = pt
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            xi = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < xi:
                inside = not inside
    return inside


def remove_collinear(poly: Sequence[P], eps: float = 1e-6) -> list[P]:
    pts = list(poly)
    changed = True
    while changed and len(pts) > 3:
        changed = False
        for i in range(len(pts)):
            p0, p1, p2 = pts[i - 1], pts[i], pts[(i + 1) % len(pts)]
            if dist(p0, p1) < eps or abs(cross(sub(p1, p0), sub(p2, p1))) < eps * max(
                1.0, dist(p0, p1) * dist(p1, p2)
            ):
                del pts[i]
                changed = True
                break
    return pts


def canonical_polygon(poly: Sequence[P]) -> tuple[tuple[float, float], ...]:
    """Collinear-free, clockwise-on-screen, starting at the min (y, x) vertex."""
    pts = remove_collinear(poly)
    if signed_area(pts) < 0:
        pts = pts[::-1]
    start = min(range(len(pts)), key=lambda i: (pts[i][1], pts[i][0]))
    return tuple(pts[start:] + pts[:start])
