"""Conservative hints from observations. Never select a unit or set the scale."""

import math
import re
import unicodedata
from collections import defaultdict

from ..vision.raw import RawExtraction
from .geometry import signed_area
from .rectify import FinalWall
from .schema import Crop, Room, ScaleSuggestion, UnitCandidate

PING_M2 = 3.305785


def area_m2(room: Room) -> float:
    return abs(signed_area([(p.x, p.y) for p in room.polygon])) / 1e6


def is_interior(room: Room) -> bool:
    # 工作陽台 is classified as utility along with indoor laundry rooms.
    return room.type != "balcony" and not (room.type == "utility" and re.search(r"陽[台臺]", room.name))


def suggest_scale(labels: list[str], rooms: list[Room], mm_per_px: float) -> ScaleSuggestion | None:
    interior = [r for r in rooms if is_interior(r)]
    total = sum(map(area_m2, interior))
    if not total:
        return None
    # Sum only rooms with printed areas for the per-room estimate.
    options = []
    for label in labels:
        text = unicodedata.normalize("NFKC", label).replace(",", "")
        match = re.search(r"(\d+(?:\.\d+)?)\s*(坪|m2|平方公尺|平方米)", text, re.I)
        if not match and "坪數" in text:
            match = re.search(r"坪數\s*:?\s*(\d+(?:\.\d+)?)\s*(坪?)$", text)
        if not match or re.search("公設|車位|陽台", text):
            continue
        area = float(match[1]) * (PING_M2 if match[2] in ("坪", "") else 1)
        if 0 < area <= 100000:
            priority = 4 if "權狀" in text else 0 if "室內" in text else 1 if "主建物" in text else 3
            options.append((priority, label, area, [], total))
    labelled = [r for r in interior if r.area_ping and area_m2(r)]
    if labelled:
        area = sum(r.area_ping or 0 for r in labelled) * PING_M2
        options.append(
            (
                2,
                f"房間標示合計（{len(labelled)} 間）",
                area,
                [r.id for r in labelled],
                sum(map(area_m2, labelled)),
            )
        )
    if not options:
        return None
    _, label, area, ids, measured = min(options, key=lambda opt: opt[0])
    # Clear polygons are already in mm, so divide back to px² before scaling.
    pixels = measured * 1e6 / mm_per_px**2
    return ScaleSuggestion(
        label=label,
        area_m2=area,
        room_ids=ids,
        mm_per_px=math.sqrt(area * 1e6 / pixels),
        implied_interior_m2=total * area / measured,
    )


def unit_candidates(
    raw: RawExtraction, walls: list[FinalWall], origin: tuple[float, float], k: float, bounds: Crop
) -> list[UnitCandidate]:
    def box(label, x, y, right, bottom):
        x = max(bounds.x, math.floor(x))
        y = max(bounds.y, math.floor(y))
        right = min(bounds.x + bounds.width, math.ceil(right))
        bottom = min(bounds.y + bounds.height, math.ceil(bottom))
        if right > x and bottom > y:
            return UnitCandidate(label=label, bbox=Crop(x=x, y=y, width=right - x, height=bottom - y))
        return None

    candidates = []
    for u in raw.unit_candidates:
        b = u.bbox
        if candidate := box(u.label, b.x, b.y, b.x + b.width, b.y + b.height):
            candidates.append(candidate)
    if len(candidates) > 1:
        return candidates

    labels = {}
    for r in raw.rooms:
        name = unicodedata.normalize("NFKC", r.name).replace(" ", "").upper()
        if re.fullmatch(r"(?:戶別:?)?[A-Z]\d{1,3}戶?|[A-Z]戶|戶別:?[A-Z]", name):
            labels[name] = r.label_at.t()

    # After splitting at junctions, connected walls share exact endpoints.
    adjacent = defaultdict(list)
    for w in walls:
        adjacent[w.a].append(w)
        adjacent[w.b].append(w)
    seen = set()
    clusters = []
    for start in adjacent:
        if start in seen:
            continue
        stack = [start]
        group = set()
        while stack:
            p = stack.pop()
            if p in seen:
                continue
            seen.add(p)
            for w in adjacent[p]:
                group.add(w)
                stack.extend([w.a, w.b])
        if len(group) < 4:
            continue
        xs = [
            (p[0] + sign * w.thickness / 2) / k + origin[0]
            for w in group
            for p in (w.a, w.b)
            for sign in (-1, 1)
        ]
        ys = [
            (p[1] + sign * w.thickness / 2) / k + origin[1]
            for w in group
            for p in (w.a, w.b)
            for sign in (-1, 1)
        ]
        if candidate := box(f"區域 {len(clusters) + 1}", min(xs), min(ys), max(xs), max(ys)):
            clusters.append(candidate)
    if len(clusters) > 1:
        largest = max(c.bbox.width * c.bbox.height for c in clusters)
        clusters = [c for c in clusters if c.bbox.width * c.bbox.height >= largest * 0.15]
        if len(clusters) > 1:
            for c in clusters:
                b = c.bbox
                for name, (x, y) in labels.items():
                    if b.x <= x <= b.x + b.width and b.y <= y <= b.y + b.height:
                        c.label = name
            return clusters[:30]

    # Label-only fallback: approximate boundaries halfway to nearby labels.
    guesses = []
    if len(labels) > 1:
        for name, (x, y) in labels.items():
            left, top, right, bottom = bounds.x, bounds.y, bounds.x + bounds.width, bounds.y + bounds.height
            for a, b in labels.values():
                if abs(a - x) > abs(b - y):
                    if a < x:
                        left = max(left, (a + x) / 2)
                    else:
                        right = min(right, (a + x) / 2)
                elif b < y:
                    top = max(top, (b + y) / 2)
                elif b > y:
                    bottom = min(bottom, (b + y) / 2)
            if candidate := box(name, left, top, right, bottom):
                guesses.append(candidate)
    return guesses[:30]
