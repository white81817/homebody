from __future__ import annotations

import pytest

from app.plan.scale import estimate_scale
from app.plan.units import parse_dimension, to_mm


@pytest.mark.parametrize(
    "text, mm",
    [
        ("3,600", 3600),
        ("3600", 3600),
        ("３，６００", 3600),
        ("３６００", 3600),
        ("360cm", 3600),
        ("360 cm", 3600),
        ("360公分", 3600),
        ("3.6M", 3600),
        ("3.6m", 3600),
        ("3.6 公尺", 3600),
        ("3600mm", 3600),
        ("12,450", 12450),
        ("2.45m", 2450),
        ("約3,600", 3600),
        ("(3,600)", 3600),
    ],
)
def test_parse_dimension_values(text: str, mm: float) -> None:
    p = parse_dimension(text)
    assert p is not None
    # unsuffixed values are interpreted as mm here only for the assertion
    assert to_mm(p.value, p.unit or "mm") == pytest.approx(mm)


@pytest.mark.parametrize("text", ["", "abc", "3,60", "D1", "W2", "主臥室", "0", "3.6坪", "-200"])
def test_parse_dimension_rejects(text: str) -> None:
    assert parse_dimension(text) is None


def test_unsuffixed_kept_ambiguous_and_decimal_preserved() -> None:
    assert parse_dimension("360").unit is None
    assert parse_dimension("3,600").unit is None
    assert parse_dimension("3.6M").value == pytest.approx(3.6)  # not 36


# --- scale ---------------------------------------------------------------

H = lambda x0, x1, y=50: ((x0, y), (x1, y))  # noqa: E731
V = lambda y0, y1, x=50: ((x, y0), (x, y1))  # noqa: E731


def dims(*items):
    return [(t, a, b) for t, (a, b) in items]


def test_scale_from_mm_chain_both_axes() -> None:
    r = estimate_scale(
        dims(("3,600", H(100, 460)), ("1,800", H(460, 640)), ("3,600", V(100, 460))),
        plan_extent_px=960,
    )
    assert r.method == "dimension_text"
    assert r.mm_per_px == pytest.approx(10.0)
    assert not r.needs_calibration
    assert r.confidence >= 0.85
    assert r.unsuffixed_unit == "mm"


def test_scale_cm_numbers_resolved_by_plausibility() -> None:
    r = estimate_scale(
        dims(("360", H(100, 460)), ("180", H(460, 640)), ("360", V(100, 460))),
        plan_extent_px=960,
    )
    assert r.unsuffixed_unit == "cm"
    assert r.mm_per_px == pytest.approx(10.0)
    assert not r.needs_calibration


def test_units_hint_wins() -> None:
    r = estimate_scale(dims(("360", H(100, 460)), ("360", V(100, 460))), plan_extent_px=960, units_hint="cm")
    assert r.mm_per_px == pytest.approx(10.0)


def test_suffixed_values_decide_unsuffixed_unit() -> None:
    r = estimate_scale(
        dims(("3.6M", H(100, 460)), ("360", V(100, 460)), ("180", V(460, 640))),
        plan_extent_px=960,
    )
    assert r.unsuffixed_unit == "cm"
    assert r.mm_per_px == pytest.approx(10.0)


def test_outlier_rejected_and_reported() -> None:
    r = estimate_scale(
        dims(
            ("3,600", H(100, 460)),
            ("1,800", H(460, 640)),
            ("4,200", H(640, 1060)),
            ("3,600", V(100, 460)),
            ("9,999", V(460, 640)),  # misread
        ),
        plan_extent_px=960,
    )
    assert r.mm_per_px == pytest.approx(10.0)
    bad = next(d for d in r.readings if d.text == "9,999")
    assert not bad.inlier
    assert r.confidence < 0.95


def test_stretched_image_axes_disagree() -> None:
    # horizontal 10 mm/px, vertical 11 mm/px → anisotropic stretch: must calibrate
    r = estimate_scale(
        dims(("3,600", H(100, 460)), ("1,800", H(460, 640)), ("3,960", V(100, 460)), ("1,980", V(460, 640))),
        plan_extent_px=960,
    )
    assert r.needs_calibration
    assert r.method == "assumed"
    assert "SCALE_INCONSISTENT" in [c for c, _ in r.warnings]


def test_single_axis_lower_confidence() -> None:
    r = estimate_scale(dims(("3,600", H(100, 460)), ("1,800", H(460, 640))), plan_extent_px=960)
    assert not r.needs_calibration
    assert r.confidence == pytest.approx(0.7)
    assert "SCALE_SINGLE_AXIS" in [c for c, _ in r.warnings]


def test_no_dimensions_assumes_and_requires_calibration() -> None:
    r = estimate_scale([], plan_extent_px=960, exterior_thickness_px=20)
    assert r.method == "assumed"
    assert r.needs_calibration
    assert r.mm_per_px == pytest.approx(10.0)  # 200 mm / 20 px
    assert [c for c, _ in r.warnings] == ["SCALE_ASSUMED"]


def test_ambiguous_units_require_calibration() -> None:
    # 300 px plan; "100"-ish numbers: as mm → ~3 m plan, as cm → ~30 m plan: both plausible
    r = estimate_scale(dims(("1000", H(0, 100)), ("1000", V(0, 100))), plan_extent_px=300)
    assert r.needs_calibration
    assert "UNITS_AMBIGUOUS" in [c for c, _ in r.warnings]


def test_mostly_inconsistent_dimensions_fail() -> None:
    r = estimate_scale(
        dims(("3,600", H(0, 360)), ("2,000", H(0, 360)), ("5,000", V(0, 360))), plan_extent_px=960
    )
    assert r.needs_calibration


def test_calibration_overrides_and_flags_disagreement() -> None:
    d = dims(("3,600", H(100, 460)), ("3,600", V(100, 460)))
    r = estimate_scale(d, plan_extent_px=960, calibration=((0, 0), (100, 0), 1000))
    assert r.method == "user_calibration"
    assert r.mm_per_px == pytest.approx(10.0)
    assert r.warnings == []
    r2 = estimate_scale(d, plan_extent_px=960, calibration=((0, 0), (100, 0), 1200))
    assert r2.mm_per_px == pytest.approx(12.0)
    assert "SCALE_INCONSISTENT" in [c for c, _ in r2.warnings]
    assert not r2.needs_calibration
