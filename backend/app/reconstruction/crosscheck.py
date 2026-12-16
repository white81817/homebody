"""Cross-check a model's 3D output against the plan (the source of truth).

Compared, each against the plan:
- ``geometry`` overall bounding box (width/depth/height) and per-room clear
  width/depth (rooms matched by exact name),
- the GLB's axis-aligned bounding box (glTF Y up; x/z horizontal).

Horizontal pairs are compared rotation-agnostically (sorted larger/smaller),
because a model may swap axes. A difference counts as a mismatch when it
exceeds ``max(tolerance_mm, tolerance_pct × plan value)``.
"""

from __future__ import annotations

from typing import Literal

import numpy as np

from ..api.models import CrossCheck, CrossCheckMismatch
from ..plan import schema as s
from ..scans.mesh import glb_triangles
from .base import RoomGeometry

Dim = Literal["width", "depth", "height"]


def plan_extents(plan: s.PlanV1) -> tuple[int, int, int] | None:
    if not plan.walls:
        return None
    xs0 = min(min(w.a.x, w.b.x) - w.thickness / 2 for w in plan.walls)
    xs1 = max(max(w.a.x, w.b.x) + w.thickness / 2 for w in plan.walls)
    ys0 = min(min(w.a.y, w.b.y) - w.thickness / 2 for w in plan.walls)
    ys1 = max(max(w.a.y, w.b.y) + w.thickness / 2 for w in plan.walls)
    h = max((w.height or plan.defaults.wall_height) for w in plan.walls)
    return round(xs1 - xs0), round(ys1 - ys0), h


def room_extents(room: s.Room) -> tuple[int, int]:
    xs = [p.x for p in room.polygon]
    ys = [p.y for p in room.polygon]
    return max(xs) - min(xs), max(ys) - min(ys)


def glb_extents(data: bytes) -> tuple[int, int, int] | None:
    """(x, z, y) extent in mm, or None if the GLB can't be read by our bounded reader."""
    try:
        tris = glb_triangles(data)
    except Exception:
        return None
    pts = tris.reshape(-1, 3)
    if not len(pts) or not np.isfinite(pts).all():
        return None
    ext = (pts.max(axis=0) - pts.min(axis=0)) * 1000
    return round(float(ext[0])), round(float(ext[2])), round(float(ext[1]))


def _horizontal(a: tuple[float, float], b: tuple[float, float]) -> list[tuple[Dim, float, float]]:
    pa, pb = sorted(a, reverse=True), sorted(b, reverse=True)
    return [("width", pa[0], pb[0]), ("depth", pa[1], pb[1])]


def cross_check(
    plan: s.PlanV1,
    geometry: RoomGeometry | None,
    glb: bytes | None,
    *,
    tolerance_pct: float,
    tolerance_mm: int,
    plan_version: int | None,
) -> CrossCheck:
    mismatches: list[CrossCheckMismatch] = []
    compared = 0
    unmatched: list[str] = []

    def compare(subject: str, source: Literal["geometry", "glb"], dim: Dim, plan_v: float, model_v: float):
        nonlocal compared
        compared += 1
        diff = abs(model_v - plan_v)
        if diff > max(tolerance_mm, plan_v * tolerance_pct / 100):
            mismatches.append(
                CrossCheckMismatch(
                    subject=subject,
                    source=source,
                    dimension=dim,
                    plan_mm=round(plan_v),
                    model_mm=round(model_v),
                    diff_mm=round(model_v - plan_v),
                    diff_pct=round((model_v - plan_v) / plan_v * 100, 1) if plan_v else 0.0,
                )
            )

    overall = plan_extents(plan)
    glb_ext = glb_extents(glb) if glb else None
    if overall is not None:
        pw, pd, ph = overall
        box = geometry.bounding_box if geometry else None
        if box is not None:
            for dim, p, m in _horizontal((pw, pd), (box.width_mm, box.depth_mm)):
                compare("overall", "geometry", dim, p, m)
            compare("overall", "geometry", "height", ph, box.height_mm)
        if glb_ext is not None:
            for dim, p, m in _horizontal((pw, pd), (glb_ext[0], glb_ext[1])):
                compare("overall", "glb", dim, p, m)
            compare("overall", "glb", "height", ph, glb_ext[2])
    if geometry is not None:
        by_name = {r.name.strip(): r for r in plan.rooms}
        for gr in geometry.rooms:
            room = by_name.get(gr.name.strip())
            if room is None:
                unmatched.append(gr.name)
                continue
            if gr.width_mm and gr.depth_mm:
                for dim, p, m in _horizontal(room_extents(room), (gr.width_mm, gr.depth_mm)):
                    compare(f"room:{room.name}", "geometry", dim, p, m)

    labels = {"width": "長", "depth": "寬", "height": "高"}
    warnings = [
        s.PlanWarning(
            code="MODEL_DIMENSION_MISMATCH",
            message=(
                f"3D 模型（{'GLB' if m.source == 'glb' else '結構資料'}）"
                f"{'整體' if m.subject == 'overall' else '「' + m.subject[5:] + '」'}"
                f"{labels[m.dimension]} {m.model_mm} mm 與平面 {m.plan_mm} mm 相差 {m.diff_mm:+d} mm"
                f"（{m.diff_pct:+.1f}%）；以平面為準。"
            ),
        )
        for m in mismatches[:50]
    ]
    return CrossCheck(
        tolerance_pct=tolerance_pct,
        tolerance_mm=tolerance_mm,
        plan_version=plan_version,
        compared=compared,
        mismatches=mismatches,
        unmatched_rooms=unmatched[:50],
        warnings=warnings,
        ok=not mismatches,
    )
