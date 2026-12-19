"""Recover missing exterior edges only where a labelled face can be closed."""

from collections import Counter
from io import BytesIO

import numpy as np
from PIL import Image, ImageDraw, ImageOps

from .geometry import P, point_in_polygon
from .rectify import FinalWall, WorkWall, rectify
from .rooms import GraphWall, find_faces
from .roomtypes import room_type_for
from .schema import MAX_WALLS


def footprint(png, size, crop):
    try:
        with Image.open(BytesIO(png)) as image:
            if image.size != size:
                return None
            if crop:
                image = image.crop((crop.x, crop.y, crop.x + crop.width, crop.y + crop.height))
            ink = np.asarray(image.convert("RGB")).min(axis=2) < 250
    except (OSError, ValueError):
        return None
    if ink.all() or not ink.any():
        return None
    # Padding gives all four borders a common outside seed.
    padded = ImageOps.expand(Image.fromarray(ink.astype("uint8")), 1)
    ImageDraw.floodfill(padded, (0, 0), 2)
    return np.asarray(padded)[1:-1, 1:-1] != 2


def uncovered(walls, labels):
    faces = find_faces([GraphWall(w.id, w.a, w.b, w.thickness) for w in walls]).faces
    return [
        (name, p)
        for name, p in labels
        if not any(not f.collapsed and point_in_polygon(p, f.centerline) for f in faces)
    ]


def repairs(mask, origin, k, walls: list[FinalWall], missing: list[tuple[str, P]]):
    exterior = [w for w in walls if w.kind == "exterior"]
    degree = Counter(p for w in walls for p in (w.a, w.b))
    # Work in local coordinates with u pointing outward, v along the outline.
    for i in (0, 1):
        j = 1 - i
        rows = mask if i == 0 else mask.T
        for sign in (1, -1):
            scan = rows[:, ::-1] if sign == 1 else rows
            edge = rows.shape[1] - scan.argmax(axis=1) if sign == 1 else -scan.argmax(axis=1)
            outline = (edge - sign * origin[i]) * k
            outline[~rows.any(axis=1)] = np.nan

            def segment(lo, hi, j=j, outline=outline):
                return outline[max(0, round(lo / k + origin[j])) : max(0, round(hi / k + origin[j]))]

            def point(u, v, i=i, sign=sign):
                return (sign * u, v) if i == 0 else (v, sign * u)

            caps = [w for w in exterior if w.a[j] == w.b[j]]
            sides = [w for w in exterior if w.a[i] == w.b[i]]
            # A free end can turn at a column onto an existing perimeter line.
            for w in caps:
                tip, base = sorted((w.a, w.b), key=lambda p, i=i, sign=sign: sign * p[i], reverse=True)
                if degree[tip] != 1 or tip[i] == base[i]:
                    continue
                v = tip[j]
                # Facing collinear ends may be a real passage, not a corner.
                if any(c.a[j] == v and min(sign * c.a[i], sign * c.b[i]) > sign * tip[i] for c in caps):
                    continue
                for s in sides:
                    u = sign * s.a[i]
                    if not 100 <= u - sign * tip[i] <= 1400:
                        continue
                    near, far = sorted((s.a[j], s.b[j]), key=lambda t, v=v: abs(t - v))
                    if (near - v) * (far - near) < 0 or abs(near - v) > 6000:
                        continue
                    lo, hi = sorted((v, near))
                    band = segment(lo - 500, hi + 500)
                    if not len(band) or np.mean(abs(band - u) < 300) < 0.75:
                        continue
                    if any(
                        min(v, far) <= p[j] <= max(v, far) and 0 < u - sign * p[i] < 6000 for _, p in missing
                    ):
                        patch = [WorkWall(tip, point(u, v), w.thickness, "exterior")]
                        if near != v:
                            patch.append(WorkWall(point(u, v), point(u, near), 120, "exterior"))
                        yield patch

            # Trace the stable outside edge opposite an exposed balcony facade.
            for name, p in missing:
                if room_type_for(name) not in ("balcony", "utility"):
                    continue
                across = [s for s in sides if min(s.a[j], s.b[j]) < p[j] < max(s.a[j], s.b[j])]
                if not across:
                    continue
                facade = max(across, key=lambda s, i=i, sign=sign: sign * s.a[i])
                inner = sign * facade.a[i]
                lo, hi = sorted((facade.a[j], facade.b[j]))
                band = segment(lo, hi)
                if len(band) < 10 or sign * p[i] <= inner:
                    continue
                rail = float(np.median(band)) - 60
                if (
                    not sign * p[i] < rail
                    or not 500 < rail - inner < 3000
                    or np.mean(abs(band - rail) < 200) < 0.85
                ):
                    continue
                if any(
                    abs(sign * s.a[i] - rail) < 300 and min(s.a[j], s.b[j]) < hi and max(s.a[j], s.b[j]) > lo
                    for s in sides
                ):
                    continue
                # Require three consecutive rows reaching the rail. A single
                # protrusion at a column notch cannot support a return.
                reaches = band >= rail
                starts = np.flatnonzero(reaches[:-2] & reaches[1:-1] & reaches[2:])
                if not len(starts):
                    continue
                first = max(0, round(lo / k + origin[j]))
                if starts[0] > 0:
                    lo = (first + starts[0] - origin[j]) * k
                if starts[-1] + 3 < len(band):
                    hi = (first + starts[-1] + 2 - origin[j]) * k
                if not lo < p[j] < hi:
                    continue
                # Complete each return from the existing cross wall, without
                # following a stepped facade into the next bay.
                patch = []
                for v in (lo, hi):
                    end = max(
                        [inner]
                        + [
                            max(sign * w.a[i], sign * w.b[i])
                            for w in caps
                            if w.a[j] == v and min(sign * w.a[i], sign * w.b[i]) <= inner
                        ]
                    )
                    if end < rail - 100:
                        patch.append(WorkWall(point(end, v), point(rail, v), 120, "exterior"))
                yield [*patch, WorkWall(point(rail, lo), point(rail, hi), 120, "exterior")]


def complete(work, openings, rect, labels, png, size, origin, k, crop):
    walls = rect.walls
    missing = uncovered(walls, labels)
    if not missing:
        return rect
    mask = footprint(png, size, crop)
    if mask is None:
        return rect
    ox, oy = origin
    if crop:
        ox -= crop.x
        oy -= crop.y

    def inside(p, tolerance=0):
        x, y = round(p[0] / k + ox), round(p[1] / k + oy)
        if not (0 <= y < mask.shape[0] and 0 <= x < mask.shape[1]):
            return False
        return mask[
            max(0, y - tolerance) : y + tolerance + 1, max(0, x - tolerance) : x + tolerance + 1
        ].any()

    eligible = [item for item in missing if inside(item[1])]
    if not eligible:
        return rect
    for patch in repairs(mask, (ox, oy), k, walls, eligible):
        if not all(
            inside((w.a[0] + t * (w.b[0] - w.a[0]), w.a[1] + t * (w.b[1] - w.a[1])), tolerance=1)
            for w in patch
            for t in np.linspace(0.05, 0.95, 20)
        ):
            continue
        trial = rectify(work + patch, openings)
        if len(trial.walls) > MAX_WALLS:
            continue
        remaining = uncovered(trial.walls, labels)
        if set(remaining) < set(missing) and (set(missing) - set(remaining)) <= set(eligible):
            rect = trial
            work = work + patch
            missing = remaining
            if not missing:
                break
    return rect
