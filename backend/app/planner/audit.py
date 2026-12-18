import math
from typing import Literal

from ..catalog import CatalogItem
from ..plan.autolayout import Box, Site, Space, edges, footprint, segment, xy
from ..plan.geometry import add, dist, dot, point_in_polygon, scale, sub
from ..plan.schema import Model, PlanV1, Pt
from ..vision.layout import Intent


class Issue(Model):
    id: str
    code: str
    severity: Literal["critical", "warning", "info"]
    item_id: str | None
    room_id: str | None
    title: str
    detail: str
    suggestion: str


class AuditResult(Model):
    score: int
    issue_count: int
    critical_count: int
    warning_count: int
    info_count: int
    issues: list[Issue]


def kind(f, catalog):
    key = f.catalog_id
    if "rug" in key:
        return "rug"
    if key.startswith(("nightstand", "side-table")):
        return "side"
    return getattr(getattr(catalog.get(key), "model", None), "primitive", key.split("-")[0])


def minimum(a, b):
    pair = {a, b}
    if "rug" in pair:
        return 0
    if pair & {"chair", "office", "stool"} and pair & {"table", "desk", "counter", "island", "vanity"}:
        return 0
    if pair & {"bed", "sofa", "sectional"} and pair & {"side", "lamp", "plant"}:
        return 0
    if "coffee" in pair and pair & {"sofa", "sectional"}:
        return 350
    return 600


def point_gap(p, b):
    delta = sub(p, b.c)
    return math.hypot(max(0, abs(dot(delta, b.u)) - b.w / 2), max(0, abs(dot(delta, b.v)) - b.d / 2))


def gap(a, b):
    # Closest points on disjoint rectangles include at least one vertex.
    return min(
        point_gap(add(add(x.c, scale(x.u, i * x.w)), scale(x.v, j * x.d)), y)
        for x, y in ((a, b), (b, a))
        for i in (-0.5, 0.5)
        for j in (-0.5, 0.5)
    )


class Floor:
    def __init__(self, plan):
        self.site = Site(plan)
        self.rooms = {r.id: r for r in plan.rooms}
        self.spaces: dict[str, Space] = {}
        self.polys = {r.id: list(map(xy, r.polygon)) for r in plan.rooms}
        self.bounds = {k: [segment(a, b) for a, b in edges(p) if a != b] for k, p in self.polys.items()}

    def room(self, b):
        return next((k for k, p in self.polys.items() if point_in_polygon(b.c, p)), None)

    def outside(self, b, r):
        return (
            not r
            or not point_in_polygon(b.c, self.polys[r])
            or any(b.overlaps(x) for x in self.bounds[r] + self.site.solid)
        )

    def blocked(self, b):
        return any(b.overlaps(x) for x in self.site.access) or any(s.hits(b) for s in self.site.swings)


def strip(b, n, size):
    return Box(add(b.c, scale(n, (b.d + size) / 2)), b.u, b.w, size)


def audit_plan(plan: PlanV1, catalog_map: dict[str, CatalogItem]) -> AuditResult:
    floor = Floor(plan)
    issues = []
    rows = []
    for f in plan.furniture or []:
        b = footprint(f)
        rows.append((f, b, kind(f, catalog_map), floor.room(b)))
    for index, (f, b, k, r) in enumerate(rows):

        def report(code, title, detail, suggestion, severity="critical", other="", f=f, r=r):
            name = f.label or (catalog_map[f.catalog_id].name_zh if f.catalog_id in catalog_map else "家具")
            issues.append(
                Issue(
                    id=f"{code}:{f.id}:{other}",
                    code=code,
                    severity=severity,
                    item_id=f.id,
                    room_id=r,
                    title=title,
                    detail=f"{name}｜{detail}",
                    suggestion=suggestion,
                )
            )

        if floor.outside(b, r):
            report("wall_overlap", "家具超出可用範圍", "家具越過房間邊界或碰到牆柱。", "請將家具往室內移。")
        if floor.blocked(b):
            report("door_blocked", "門口受阻", "開門或進出空間不足。", "請避開門扇，門前留出至少 80 公分。")
        obstacles = floor.bounds.get(r, []) + floor.site.solid
        if (
            r
            and k != "rug"
            and max(b.w, b.d) >= 1200
            and any(strip(b, b.v, 600).overlaps(x) for x in obstacles)
        ):
            report(
                "narrow_walkway", "家具前方太窄", "正前方淨寬不足 60 公分。", "請轉向或往後移。", "warning"
            )
        for g, c, other_kind, s in rows[:index]:
            if (k == "rug") != (other_kind == "rug"):
                continue
            if b.overlaps(c):
                report(
                    "furniture_overlap",
                    "家具重疊",
                    "兩件家具占用同一處空間。",
                    "請移開其中一件。",
                    other=g.id,
                )
            elif (
                r
                and r == s
                and (m := minimum(k, other_kind))
                and b.grow(m).overlaps(c)
                and gap(b, c) < m - 1e-6
            ):
                report(
                    "narrow_walkway",
                    "家具間距不足",
                    f"間距只有 {gap(b, c) / 10:.1f} 公分。",
                    f"建議至少留 {m // 10} 公分。",
                    "warning",
                    g.id,
                )
            if (
                r
                and r == s
                and {k, other_kind} & {"sofa", "sectional"}
                and {k, other_kind} & {"tv", "tv_screen"}
            ):
                d = dist(b.c, c.c)
                if d < 1800 or d > 4200:
                    report(
                        "tv_distance",
                        "觀看距離過近" if d < 1800 else "觀看距離過遠",
                        f"沙發與電視相距 {d / 1000:.2f} 公尺。",
                        "建議調整至 1.8 至 4.2 公尺。",
                        "warning" if d < 1800 else "info",
                        g.id,
                    )
        if k == "bed" and b.w >= 1500:
            obstacles.extend(c for g, c, other_kind, s in rows if g != f and s == r and other_kind != "rug")
            side = Box(b.c, b.v, b.d, b.w)
            if all(any(strip(side, scale(b.u, i), 500).overlaps(x) for x in obstacles) for i in (-1, 1)):
                report(
                    "bed_clearance",
                    "床側空間不足",
                    "床的兩側都不足 50 公分。",
                    "請至少留一側方便上下床。",
                    "warning",
                )
    a, w, i = [sum(x.severity == s for x in issues) for s in ("critical", "warning", "info")]
    return AuditResult(
        score=max(0, 100 - 18 * a - 7 * w - 3 * i),
        issue_count=len(issues),
        critical_count=a,
        warning_count=w,
        info_count=i,
        issues=issues,
    )


def place(floor, r, f, others, catalog, seed=0, wide=False):
    xs, ys = zip(*floor.polys[r], strict=True)
    k = kind(f, catalog)
    fixed = [(footprint(g), kind(g, catalog)) for g in others]
    best = None
    cost = math.inf

    def positions(values, size):
        lo = math.ceil(min(values) + size / 2)
        hi = math.floor(max(values) - size / 2)
        mid = (lo + hi) // 2
        step = max(350, (hi - lo) // 10)
        return list(dict.fromkeys([lo, hi, mid, lo + 100, hi - 100, *range(lo + step, hi, step)]))

    def candidates():
        if f.catalog_id in catalog:
            if r not in floor.spaces:
                floor.spaces[r] = Space(floor.rooms[r], floor.site)
            item = catalog[f.catalog_id].model_copy(update={"width_mm": f.size.w, "depth_mm": f.size.d})
            anchors = {key: box for box, key in fixed if floor.room(box) == r}
            anchor = "against_longest_wall"
            if k == "chair" and "table" in anchors:
                anchor = "around_table"
            elif k == "coffee" and "sofa" in anchors:
                anchor = "beside_sofa"
            elif k == "side" and "bed" in anchors:
                anchor = "beside_bed"
            elif k == "table":
                anchor = "center"
            intent = Intent(catalogId=item.id, anchor=anchor)
            for center, u in floor.spaces[r].candidates(item, intent, seed, anchors):
                yield round(center[0]), round(center[1]), math.degrees(math.atan2(u[1], u[0]))
        for angle in dict.fromkeys([f.rotation, *[(seed + i) % 4 * 90 for i in range(4)]]):
            candidate = f.model_copy(update={"rotation": angle})
            box = footprint(candidate)
            for x in positions(xs, 2 * box.radius((1, 0))):
                for y in positions(ys, 2 * box.radius((0, 1))):
                    yield x, y, angle

    for x, y, angle in candidates():
        candidate = f.model_copy(update={"rotation": angle})
        box = footprint(candidate)
        b = Box((x, y), box.u, box.w, box.d)
        if floor.outside(b, r) or floor.blocked(b):
            continue
        penalty = 0
        if (
            k != "rug"
            and max(b.w, b.d) >= 1200
            and any(strip(b, b.v, 600).overlaps(o) for o in floor.bounds[r] + floor.site.solid)
        ):
            penalty += 10
        for c, other_kind in fixed:
            if (k == "rug") != (other_kind == "rug"):
                continue
            if b.overlaps(c):
                break
            m = minimum(k, other_kind)
            if m and b.grow(m + 300).overlaps(c):
                d = gap(b, c)
                if d < m:
                    penalty += 10 + (m - d) / 600
                elif wide and d < 900:
                    penalty += 1
            if k in ("tv", "tv_screen") and other_kind in ("sofa", "sectional"):
                penalty += (
                    abs(dist(b.c, c.c) - 3000) / 1000 + abs(dot(sub(b.c, c.c), c.u)) / 500 + 1 + dot(b.v, c.v)
                )
        else:
            if penalty < cost:
                best = candidate.model_copy(update={"at": Pt(x=x, y=y)})
                cost = penalty
                if not cost:
                    return best
    return best


def autofix_plan(plan: PlanV1, catalog_map: dict[str, CatalogItem]) -> tuple[PlanV1, list[str], AuditResult]:
    result = plan.model_copy(deep=True)
    floor = Floor(plan)
    items = result.furniture or []
    changes = []
    audit = audit_plan(result, catalog_map)
    remaining = {i.id for i in audit.issues}
    attempted = set()
    for issue in sorted(audit.issues, key=lambda i: i.severity != "critical"):
        if (
            issue.code not in {"wall_overlap", "door_blocked", "furniture_overlap", "narrow_walkway"}
            or issue.id not in remaining
            or issue.item_id in attempted
        ):
            continue
        attempted.add(issue.item_id)
        idx = next(i for i, f in enumerate(items) if f.id == issue.item_id)
        f = items[idx]
        if not floor.polys:
            break
        r = issue.room_id or min(
            floor.bounds,
            key=lambda key: min((point_gap(xy(f.at), e) for e in floor.bounds[key]), default=math.inf),
        )
        moved = place(floor, r, f, items[:idx] + items[idx + 1 :], catalog_map, wide=True)
        if not moved:
            continue
        items[idx] = moved
        new = audit_plan(result, catalog_map)
        if (new.critical_count, new.warning_count, new.info_count) < (
            audit.critical_count,
            audit.warning_count,
            audit.info_count,
        ):
            remaining = {i.id for i in new.issues}
            audit = new
            name = catalog_map[f.catalog_id].name_zh if f.catalog_id in catalog_map else "家具"
            changes.append(f"已調整{name}的位置，改善「{issue.title}」問題。")
        else:
            items[idx] = f
    return result, changes, audit


def widen(plan, floor, catalog, rooms):
    """Give the closest pair more space even if they already meet the 600 mm minimum."""
    items = plan.furniture or []
    boxes = [footprint(f) for f in items]

    def clearance(i, b):
        return min(
            (
                gap(b, c)
                for j, c in enumerate(boxes)
                if i != j
                and floor.room(c) == floor.room(b)
                and minimum(kind(items[i], catalog), kind(items[j], catalog)) == 600
            ),
            default=math.inf,
        )

    ranked = sorted((clearance(i, b), i) for i, b in enumerate(boxes) if floor.room(b) in rooms)
    for distance, i in ranked:
        if distance >= 900:
            break
        old = items[i]
        moved = place(floor, floor.room(boxes[i]), old, items[:i] + items[i + 1 :], catalog, wide=True)
        if moved and clearance(i, footprint(moved)) > distance + 1:
            before = audit_plan(plan, catalog)
            items[i] = moved
            after = audit_plan(plan, catalog)
            if after.score >= before.score and after.critical_count <= before.critical_count:
                return
            items[i] = old
