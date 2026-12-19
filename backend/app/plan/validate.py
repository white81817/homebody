"""Output-eligibility checks (review #3): a structurally valid draft can be
saved, but sheets/walk are generated only when ``issues`` is empty."""

from __future__ import annotations

import itertools
from typing import Annotated, Literal

from pydantic import Field

from .geometry import is_simple_polygon, signed_area
from .schema import Id, Model, PlanV1

IssueCode = Literal[
    "MULTI_UNIT",
    "NEEDS_CALIBRATION",
    "OPENING_OUT_OF_WALL",
    "OPENING_OVERLAP",
    "OPENING_TOO_TALL",
    "ROOM_NOT_SIMPLE",
    "ROOM_TOO_SMALL",
    "NO_ROOMS",
]


class Issue(Model):
    code: IssueCode
    message: Annotated[str, Field(max_length=500)]
    refs: list[Id] = Field(default_factory=list)


MIN_ROOM_M2 = 0.5


def scale_confirmed(plan: PlanV1) -> bool:
    method = plan.source.scale_method if plan.source else plan.scale_confirmation
    return method in ("user_calibration", "user_area") and not (
        plan.extraction and plan.extraction.needs_calibration
    )


def output_issues(plan: PlanV1) -> list[Issue]:
    issues: list[Issue] = []
    if plan.extraction and plan.extraction.unit_candidates:
        issues.append(Issue(code="MULTI_UNIT", message="請先選擇一戶或手動框選後重新辨識。"))
    if (plan.source or plan.walls or plan.rooms) and not scale_confirmed(plan):
        issues.append(
            Issue(code="NEEDS_CALIBRATION", message="比例尺尚未確認，請以已知長度或室內坪數校正後再輸出。")
        )
    walls = {w.id: w for w in plan.walls}
    by_wall: dict[str, list] = {}
    for o in plan.openings:
        w = walls[o.wall_id]
        if o.offset + o.width > w.length + 0.5:
            issues.append(
                Issue(code="OPENING_OUT_OF_WALL", message="門窗超出所在牆的長度。", refs=[o.id, w.id])
            )
        wall_h = w.height or plan.defaults.wall_height
        if o.sill + o.height > wall_h:
            issues.append(Issue(code="OPENING_TOO_TALL", message="門窗頂部高於牆高。", refs=[o.id, w.id]))
        by_wall.setdefault(o.wall_id, []).append(o)
    for os_ in by_wall.values():
        os_.sort(key=lambda o: o.offset)
        for a, b in itertools.pairwise(os_):
            if b.offset < a.offset + a.width:
                issues.append(
                    Issue(code="OPENING_OVERLAP", message="同一面牆上的門窗重疊。", refs=[a.id, b.id])
                )
    if not plan.rooms and plan.walls:
        issues.append(Issue(code="NO_ROOMS", message="沒有可輸出的房間。"))
    for r in plan.rooms:
        pts = [(float(p.x), float(p.y)) for p in r.polygon]
        if not is_simple_polygon(pts):
            issues.append(Issue(code="ROOM_NOT_SIMPLE", message=f"「{r.name}」的邊界自我交錯。", refs=[r.id]))
        elif abs(signed_area(pts)) / 1e6 < MIN_ROOM_M2:
            issues.append(Issue(code="ROOM_TOO_SMALL", message=f"「{r.name}」面積小於 0.5 m²。", refs=[r.id]))
    return issues
