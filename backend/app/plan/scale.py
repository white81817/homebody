"""Pixel → millimetre scale from dimension strings (deterministic, no LLM maths).

Rules (docs/MVP_PLAN.md §3.2, review #4):
- Each readable dimension gives ``mm_per_px = value_mm / |b − a|px``.
- Unsuffixed numbers share one unit for the whole plan (mm or cm). The unit is
  taken from the provider's ``units_hint`` / a user override, else from
  suffixed dimensions, else from plausibility of the implied overall size.
  If both readings are plausible → ``UNITS_AMBIGUOUS``.
- Median, inliers within ±3 %, ≥ 2 inliers and ≥ half of the readings.
- Horizontal and vertical inliers are compared independently; > 3 %
  disagreement means the image is stretched → ``SCALE_INCONSISTENT``.
- Printed dimensions are provisional. Area suggestions are handled separately in review.py.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field
from typing import Literal

from .units import parse_dimension, to_mm

INLIER_TOL = 0.03
AXIS_TOL = 0.03
MIN_SPAN_PX = 20.0
PLAUSIBLE_PLAN_MM = (2500.0, 40000.0)  # longest side of one apartment
ASSUMED_EXTERIOR_MM = 200.0

Axis = Literal["h", "v", "other"]


@dataclass
class DimReading:
    index: int
    text: str
    a: tuple[float, float]
    b: tuple[float, float]
    value: float
    unit: str | None  # None = unsuffixed
    length_px: float
    axis: Axis
    value_mm: float | None = None
    ratio: float | None = None
    inlier: bool = False


@dataclass
class ScaleResult:
    mm_per_px: float
    method: Literal["dimension_text", "user_calibration", "assumed"]
    confidence: float
    needs_calibration: bool
    readings: list[DimReading]
    warnings: list[tuple[str, str]] = field(default_factory=list)  # (code, zh message)
    unsuffixed_unit: str | None = None


def axis_of(a: tuple[float, float], b: tuple[float, float]) -> Axis:
    dx, dy = abs(b[0] - a[0]), abs(b[1] - a[1])
    if dy <= dx * math.tan(math.radians(3)):
        return "h"
    if dx <= dy * math.tan(math.radians(3)):
        return "v"
    return "other"


def read_dimensions(dims: list[tuple[str, tuple[float, float], tuple[float, float]]]) -> list[DimReading]:
    out: list[DimReading] = []
    for i, (text, a, b) in enumerate(dims):
        parsed = parse_dimension(text)
        if parsed is None:
            continue
        length_px = math.dist(a, b)
        if length_px < MIN_SPAN_PX:
            continue
        out.append(
            DimReading(
                index=i,
                text=text,
                a=a,
                b=b,
                value=parsed.value,
                unit=parsed.unit,
                length_px=length_px,
                axis=axis_of(a, b),
            )
        )
    return out


def _median_ratio(readings: list[DimReading], unsuffixed_unit: str) -> float | None:
    ratios = []
    for r in readings:
        unit = r.unit or unsuffixed_unit
        ratios.append(to_mm(r.value, unit) / r.length_px)  # type: ignore[arg-type]
    return statistics.median(ratios) if ratios else None


def _choose_unit(
    readings: list[DimReading], units_hint: str | None, plan_extent_px: float
) -> tuple[str | None, bool]:
    """Return (unit for unsuffixed numbers, ambiguous?)."""
    unsuffixed = [r for r in readings if r.unit is None]
    if not unsuffixed:
        return None, False
    if units_hint in ("mm", "cm"):
        return units_hint, False
    suffixed = [r for r in readings if r.unit is not None]
    if suffixed:
        ref = statistics.median(to_mm(r.value, r.unit) / r.length_px for r in suffixed)  # type: ignore[arg-type]
        best = min(
            ("mm", "cm"),
            key=lambda u: abs(math.log(_median_ratio(unsuffixed, u) / ref)),  # type: ignore[operator]
        )
        return best, False
    plausible = []
    for u in ("mm", "cm"):
        m = _median_ratio(unsuffixed, u)
        if m is not None and PLAUSIBLE_PLAN_MM[0] <= plan_extent_px * m <= PLAUSIBLE_PLAN_MM[1]:
            plausible.append(u)
    if len(plausible) == 1:
        return plausible[0], False
    if len(plausible) == 2:
        return "mm", True
    # Neither plausible: keep mm (TW default) but let the scale step fail loudly.
    return "mm", True


def estimate_scale(
    dims: list[tuple[str, tuple[float, float], tuple[float, float]]],
    *,
    plan_extent_px: float,
    units_hint: str | None = None,
    exterior_thickness_px: float | None = None,
    calibration: tuple[tuple[float, float], tuple[float, float], float] | None = None,
) -> ScaleResult:
    readings = read_dimensions(dims)
    warnings: list[tuple[str, str]] = []
    unsuffixed_unit, ambiguous = _choose_unit(readings, units_hint, plan_extent_px)
    for r in readings:
        r.value_mm = to_mm(r.value, r.unit or unsuffixed_unit or "mm")  # type: ignore[arg-type]
        r.ratio = r.value_mm / r.length_px

    # --- user calibration overrides everything -----------------------------
    if calibration is not None:
        (a, b, length_mm) = calibration
        px = math.dist(a, b)
        if px < MIN_SPAN_PX:
            raise ValueError("calibration points are too close together")
        mm_per_px = length_mm / px
        for r in readings:
            r.inlier = r.ratio is not None and abs(r.ratio / mm_per_px - 1) <= INLIER_TOL
        disagree = [r for r in readings if not r.inlier]
        if readings and len(disagree) > len(readings) / 2:
            warnings.append(
                (
                    "SCALE_INCONSISTENT",
                    "多數圖面標註尺寸與您輸入的校正長度不一致，請確認校正點與長度。",
                )
            )
        return ScaleResult(
            mm_per_px=mm_per_px,
            method="user_calibration",
            confidence=1.0,
            needs_calibration=False,
            readings=readings,
            warnings=warnings,
            unsuffixed_unit=unsuffixed_unit,
        )

    def assumed(reason_code: str, reason: str) -> ScaleResult:
        warnings.append((reason_code, reason))
        if exterior_thickness_px and exterior_thickness_px > 0:
            mm_per_px = ASSUMED_EXTERIOR_MM / exterior_thickness_px
        else:
            mm_per_px = 10.0
        if reason_code != "SCALE_ASSUMED":
            warnings.append(
                ("SCALE_ASSUMED", "比例尺暫以外牆厚 200 mm 推估，輸出前請以已知長度或室內坪數校正。")
            )
        return ScaleResult(
            mm_per_px=mm_per_px,
            method="assumed",
            confidence=0.1,
            needs_calibration=True,
            readings=readings,
            warnings=warnings,
            unsuffixed_unit=unsuffixed_unit,
        )

    if ambiguous:
        return assumed(
            "UNITS_AMBIGUOUS",
            "無法判斷標註尺寸單位為 mm 或 cm，請選擇單位或以已知長度校正。",
        )
    if len(readings) < 2:
        return assumed(
            "SCALE_ASSUMED",
            "圖面上可讀的尺寸標註不足，比例尺暫以外牆厚 200 mm 推估，輸出前請以已知長度或室內坪數校正。",
        )

    stretch_msg = "水平與垂直方向的比例不一致（圖片可能被拉伸），請重新擷取原比例圖片或以已知長度校正。"
    # Axes first: a stretched axis must not be mistaken for a set of outliers.
    axis_meds = {}
    for ax in ("h", "v"):
        rs = [r.ratio for r in readings if r.axis == ax]
        if len(rs) >= 2:
            m = statistics.median(rs)
            if sum(abs(x / m - 1) <= INLIER_TOL for x in rs) >= 2:  # type: ignore[operator]
                axis_meds[ax] = m
    if len(axis_meds) == 2 and abs(axis_meds["h"] / axis_meds["v"] - 1) > AXIS_TOL:
        return assumed("SCALE_INCONSISTENT", stretch_msg)

    med = statistics.median(r.ratio for r in readings)  # type: ignore[misc]
    for r in readings:
        r.inlier = abs(r.ratio / med - 1) <= INLIER_TOL  # type: ignore[operator]
    inliers = [r for r in readings if r.inlier]
    if len(inliers) < 2 or len(inliers) < len(readings) / 2:
        for r in readings:
            r.inlier = False
        return assumed(
            "SCALE_INCONSISTENT",
            "圖面尺寸標註彼此不一致，無法可靠推算比例尺，請以已知長度校正。",
        )

    h = [r.ratio for r in inliers if r.axis == "h"]
    v = [r.ratio for r in inliers if r.axis == "v"]
    if h and v:
        hm, vm = statistics.median(h), statistics.median(v)  # type: ignore[type-var]
        if abs(hm / vm - 1) > AXIS_TOL:  # type: ignore[operator]
            for r in readings:
                r.inlier = False
            return assumed("SCALE_INCONSISTENT", stretch_msg)
    mm_per_px = statistics.median(r.ratio for r in inliers)  # type: ignore[misc]
    outlier_frac = 1 - len(inliers) / len(readings)
    if h and v:
        confidence = 0.95 if len(inliers) >= 4 else 0.85
    else:
        confidence = 0.7
        warnings.append(
            (
                "SCALE_SINGLE_AXIS",
                "僅有單一方向的尺寸標註可用，另一方向的比例無法交叉驗證。",
            )
        )
    confidence = max(0.0, confidence - 0.3 * outlier_frac)
    return ScaleResult(
        mm_per_px=mm_per_px,
        method="dimension_text",
        confidence=round(confidence, 3),
        needs_calibration=False,
        readings=readings,
        warnings=warnings,
        unsuffixed_unit=unsuffixed_unit,
    )
