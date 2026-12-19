"""Golden tests: sample RawExtraction → PlanV1 equals the hand-specified expected plan."""

from __future__ import annotations

import copy
import math

import pytest
from helpers import (
    calibration_for_sample,
    codes,
    jitter,
    openings_by_key,
    polygons_close,
    rooms_by_name,
    run,
    shuffled,
    wall_set,
)

from app.plan import schema as s
from app.plan.validate import output_issues


def test_clean_sample_matches_expected_exactly(sample_raw_dict, sample_expected) -> None:
    plan = run(sample_raw_dict).plan
    assert codes(plan) == []
    assert plan.source.scale_method == "dimension_text"
    assert plan.source.transform.mm_per_px == pytest.approx(10.0)
    assert (plan.source.transform.origin_px.x, plan.source.transform.origin_px.y) == (150, 150)
    got = plan.model_dump(by_alias=True, exclude_none=True)
    # walls: identical ids, geometry, thickness and kind
    strip = lambda ws: [{k: w[k] for k in ("id", "a", "b", "thickness", "kind")} for w in ws]  # noqa: E731
    assert strip(got["walls"]) == strip(sample_expected["walls"])
    # openings: identical (ids follow wall order then offset)
    assert got["openings"] == sample_expected["openings"]
    # rooms: same ids, names, types, area; polygons equal up to collinear vertices / start
    assert [(r["id"], r["name"], r["type"], r.get("areaPing")) for r in got["rooms"]] == [
        (r["id"], r["name"], r["type"], r.get("areaPing")) for r in sample_expected["rooms"]
    ]
    assert rooms_by_name(got["rooms"]) == rooms_by_name(sample_expected["rooms"])
    assert plan.extraction.unplaced_openings == []
    assert plan.extraction.needs_calibration
    assert [i.code for i in output_issues(plan)] == ["NEEDS_CALIBRATION"]


def test_room_edges_reference_the_right_wall_sides(sample_raw_dict) -> None:
    plan = run(sample_raw_dict).plan
    walls = {w.id: w for w in plan.walls}
    master = next(r for r in plan.rooms if r.name == "主臥室")
    assert len(master.edges) == len(master.polygon)
    for i, e in enumerate(master.edges):
        assert e is not None
        p, q = master.polygon[i], master.polygon[(i + 1) % len(master.polygon)]
        w = walls[e.wall_id]
        # the clear edge is parallel to its wall and offset by half the thickness
        if p.y == q.y:
            assert w.a.y == w.b.y and abs(p.y - w.a.y) == w.thickness // 2
        else:
            assert w.a.x == w.b.x and abs(p.x - w.a.x) == w.thickness // 2
    top = next(e for i, e in enumerate(master.edges) if master.polygon[i].y == 100)
    assert walls[top.wall_id].a.y == 0 and top.side == "right"  # top wall a→b runs +x
    # the shared partition between 主臥室 and 衛浴 is seen from opposite sides
    bath = next(r for r in plan.rooms if r.name == "衛浴")
    shared = {e.wall_id: e.side for e in master.edges if e} | {}
    bath_sides = {e.wall_id: e.side for e in bath.edges if e}
    common = set(shared) & set(bath_sides)
    assert common and all(shared[w] != bath_sides[w] for w in common)


@pytest.mark.parametrize("seed", range(8))
def test_shuffled_and_reversed_input_gives_same_plan(sample_raw_dict, seed) -> None:
    ref = run(sample_raw_dict).plan
    plan = run(shuffled(sample_raw_dict, seed)).plan
    assert wall_set(plan.walls) == wall_set(ref.walls)
    assert rooms_by_name(plan.rooms) == rooms_by_name(ref.rooms)
    assert openings_by_key(plan) == openings_by_key(ref)
    assert codes(plan) == []


def test_jittered_input_within_tolerance(sample_raw_dict, sample_expected) -> None:
    """±2 px noise at 10 mm/px = ±20 mm per point before fitting."""
    plan = run(jitter(sample_raw_dict, 2.0)).plan
    assert "OPENING_UNATTACHED" not in codes(plan)
    exp_walls = wall_set(sample_expected["walls"])
    got_walls = wall_set(plan.walls)
    assert len(got_walls) == len(exp_walls)
    for (a, b), _t in exp_walls.items():
        match = min(got_walls, key=lambda k: math.dist(k[0], a) + math.dist(k[1], b))
        # ±20 mm noise + 10 mm quantisation per axis
        assert math.dist(match[0], a) <= 40 and math.dist(match[1], b) <= 40
    exp_rooms = rooms_by_name(sample_expected["rooms"])
    got_rooms = rooms_by_name(plan.rooms)
    assert set(got_rooms) == set(exp_rooms)
    for name, (typ, poly) in exp_rooms.items():
        assert got_rooms[name][0] == typ
        assert polygons_close(got_rooms[name][1], poly, 50), name
    exp_o = sorted(openings_by_key(sample_expected).values(), key=lambda o: (o["width"], o["offset"]))
    got_o = sorted(openings_by_key(plan).values(), key=lambda o: (o["width"], o["offset"]))
    assert len(got_o) == len(exp_o)
    for g, e in zip(got_o, exp_o, strict=True):
        assert abs(g["offset"] - e["offset"]) <= 40 and abs(g["width"] - e["width"]) <= 40
        assert g["swing"] == e["swing"]


def test_cm_dimension_text_gives_identical_geometry(sample_raw_dict) -> None:
    raw = copy.deepcopy(sample_raw_dict)
    for d in raw["dimensions"]:
        d["text"] = str(int(d["text"].replace(",", "")) // 10)  # "3,600" → "360"
    ref = run(sample_raw_dict).plan
    plan = run(raw).plan
    assert wall_set(plan.walls) == wall_set(ref.walls)
    assert rooms_by_name(plan.rooms) == rooms_by_name(ref.rooms)
    assert {a.value_mm for a in plan.annotations} == {a.value_mm for a in ref.annotations}


def test_fullwidth_and_metre_text(sample_raw_dict) -> None:
    raw = copy.deepcopy(sample_raw_dict)
    raw["dimensions"][0]["text"] = "３，６００"
    raw["dimensions"][3]["text"] = "9.6M"
    plan = run(raw).plan
    assert plan.source.transform.mm_per_px == pytest.approx(10.0)
    assert all(a.used_for_scale for a in plan.annotations)


def test_no_dimensions_requires_calibration_then_replay_matches(sample_raw_dict, sample_expected) -> None:
    raw = copy.deepcopy(sample_raw_dict)
    raw["dimensions"] = []
    raw["walls"] = [dict(w, thickness_px=w["thickness_px"] * 1.25) for w in raw["walls"]]  # 250 mm?
    draft = run(raw).plan
    assert "SCALE_ASSUMED" in codes(draft)
    assert draft.extraction.needs_calibration
    assert draft.source.scale_method == "assumed"
    assert [i.code for i in output_issues(draft)][:1] == ["NEEDS_CALIBRATION"]
    # replay the same pixel observations with a user calibration
    raw_ok = copy.deepcopy(sample_raw_dict)
    raw_ok["dimensions"] = []
    fixed = run(raw_ok, calibration=calibration_for_sample(), origin_px=(150.0, 150.0)).plan
    assert fixed.source.scale_method == "user_calibration"
    assert not fixed.extraction.needs_calibration
    assert wall_set(fixed.walls) == wall_set(sample_expected["walls"])
    assert rooms_by_name(fixed.rooms) == rooms_by_name(sample_expected["rooms"])


def test_stretched_image_blocks_metric_output(sample_raw_dict) -> None:
    raw = copy.deepcopy(sample_raw_dict)
    for d in raw["dimensions"]:
        if d["a"]["x"] == d["b"]["x"]:  # vertical chains read 8 % larger
            d["text"] = f"{round(int(d['text'].replace(',', '')) * 1.08):,}"
    plan = run(raw).plan
    assert "SCALE_INCONSISTENT" in codes(plan)
    assert plan.extraction.needs_calibration


def test_origin_is_fixed_on_recalibration(sample_raw_dict) -> None:
    first = run(sample_raw_dict)
    again = run(sample_raw_dict, origin_px=first.origin_px, calibration=calibration_for_sample())
    assert again.origin_px == first.origin_px
    assert wall_set(again.plan.walls) == wall_set(first.plan.walls)


def test_door_gaps_are_bridged_into_continuous_hosts(sample_raw_dict, sample_expected) -> None:
    """Some models draw walls with gaps at doors; the opening must bridge them."""
    raw = copy.deepcopy(sample_raw_dict)
    # split the y=3600 partition (px y=510) at D2/D3/D4 door jambs
    part = next(w for w in raw["walls"] if w["a"]["y"] == w["b"]["y"] == 510)
    raw["walls"].remove(part)
    xs = [150, 390, 480, 540, 620, 720, 810, 1110]  # px; gaps at 390–480, 540–620, 720–810
    for x0, x1 in zip(xs[0::2], xs[1::2], strict=True):
        raw["walls"].append(dict(part, a={"x": x0, "y": 510}, b={"x": x1, "y": 510}))
    plan = run(raw).plan
    assert codes(plan) == []
    assert wall_set(plan.walls) == wall_set(sample_expected["walls"])
    assert openings_by_key(plan) == openings_by_key(sample_expected)


def test_short_gap_without_opening_is_closed_by_snapping(sample_raw_dict, sample_expected) -> None:
    raw = copy.deepcopy(sample_raw_dict)
    w = next(w for w in raw["walls"] if w["a"]["x"] == w["b"]["x"] == 510 and w["a"]["y"] == 150)
    w["a"] = {"x": 510, "y": 158}  # 8 px = 80 mm short of the exterior axis
    plan = run(raw).plan
    assert wall_set(plan.walls) == wall_set(sample_expected["walls"])


def test_unattached_opening_is_kept_for_manual_fix(sample_raw_dict) -> None:
    raw = copy.deepcopy(sample_raw_dict)
    raw["openings"].append({"type": "door", "a": {"x": 300, "y": 300}, "b": {"x": 390, "y": 300}})
    plan = run(raw).plan
    assert "OPENING_UNATTACHED" in codes(plan)
    (u,) = plan.extraction.unplaced_openings
    assert (u.a_px.x, u.b_px.x) == (300, 390)
    assert len(plan.openings) == 11


def test_opening_perpendicular_to_wall_is_not_hosted(sample_raw_dict) -> None:
    raw = copy.deepcopy(sample_raw_dict)
    raw["openings"] = [{"type": "window", "a": {"x": 300, "y": 140}, "b": {"x": 300, "y": 160}}]
    plan = run(raw).plan
    assert plan.openings == []
    assert len(plan.extraction.unplaced_openings) == 1


def test_overlapping_openings_flagged(sample_raw_dict) -> None:
    raw = copy.deepcopy(sample_raw_dict)
    raw["openings"].append({"type": "window", "a": {"x": 400, "y": 150}, "b": {"x": 460, "y": 150}})
    plan = run(raw).plan
    assert "OPENING_OVERLAP" in codes(plan)
    assert "OPENING_OVERLAP" in [i.code for i in output_issues(plan)]


def test_opening_swing_follows_hinge_and_side(sample_raw_dict) -> None:
    raw = copy.deepcopy(sample_raw_dict)
    d1 = next(o for o in raw["openings"] if o.get("label") == "D1")
    d1["hinge_at"] = d1["b"]  # hinge on the other jamb
    d1["swing_toward"] = {"x": 100, "y": 585}  # outward, into the corridor (x < wall)
    plan = run(raw).plan
    o = next(o for o in plan.openings if o.label == "D1")
    assert o.swing == s.Swing(hinge="b", side="right")
    assert o.assumed == ["height", "sill"]


def test_door_without_swing_info_has_no_guessed_swing(sample_raw_dict) -> None:
    raw = copy.deepcopy(sample_raw_dict)
    for o in raw["openings"]:
        o.pop("hinge_at", None)
        o.pop("swing_toward", None)
    plan = run(raw).plan
    assert all(o.swing is None for o in plan.openings)


def test_orphan_and_unlabeled(sample_raw_dict) -> None:
    raw = copy.deepcopy(sample_raw_dict)
    raw["rooms"] = [r for r in raw["rooms"] if r["name"] != "廚房"]
    raw["rooms"].append({"name": "儲藏室", "label_at": {"x": 1200, "y": 50}})  # outside the unit
    plan = run(raw).plan
    assert "UNLABELED_ROOM" in codes(plan)
    assert "ORPHAN_LABEL" in codes(plan)
    assert any(r.name == "未命名空間" for r in plan.rooms)


def test_area_mismatch_is_warning_only(sample_raw_dict) -> None:
    raw = copy.deepcopy(sample_raw_dict)
    next(r for r in raw["rooms"] if r["name"] == "主臥室")["area_ping"] = 6.0
    plan = run(raw).plan
    assert "AREA_MISMATCH" in codes(plan)
    assert plan.extraction.needs_calibration


def test_columns_are_flagged_not_silently_modeled(sample_raw_dict) -> None:
    raw = copy.deepcopy(sample_raw_dict)
    raw["columns"] = [{"polygon": [{"x": 600, "y": 500}, {"x": 640, "y": 500}, {"x": 640, "y": 540}]}]
    plan = run(raw).plan
    assert "COLUMN_NOT_MODELED" in codes(plan)
    assert len(plan.columns) == 1


def test_angled_wall_flagged(sample_raw_dict) -> None:
    raw = copy.deepcopy(sample_raw_dict)
    raw["walls"].append(
        {"a": {"x": 800, "y": 160}, "b": {"x": 1000, "y": 400}, "thickness_px": 12, "kind": "partition"}
    )
    plan = run(raw).plan
    assert "ANGLED_WALL" in codes(plan)


def test_empty_extraction_is_valid_draft() -> None:
    plan = run({"walls": [], "openings": [], "rooms": [], "dimensions": []}).plan
    assert plan.walls == [] and plan.rooms == []
    assert plan.extraction.needs_calibration


def test_jitter_and_passage():
    from app.plan.rectify import WorkWall, rectify

    walls = [
        WorkWall(a, b, 150, "partition")
        for a, b in [
            ((0, 0), (0, 1300)),
            ((70, 1300), (70, 2800)),
            ((-1000, 2970), (1000, 2970)),
            ((1650, 2970), (3000, 2970)),
            ((3150, 3100), (3150, 5000)),
        ]
    ]
    result = rectify(walls, [])
    assert result == rectify(walls[::-1], [])
    edges = [(w.a, w.b) for w in result.walls]
    assert len(edges) == 5
    assert edges[0][1] == edges[1][1] == edges[2][0]
    assert edges[2][1] == (1000, 2970)
    assert edges[3] == ((1650, 2970), (3150, 2970))


def test_preserve_partial_opening_and_jamb():
    from app.plan.rectify import WorkWall, rectify

    walls = [
        WorkWall((0, 0), (1000, 0), 200, "interior"),
        WorkWall((1240, 0), (2400, 0), 200, "interior"),
        WorkWall((1120, 0), (1120, 1500), 150, "partition"),
    ]
    result = rectify(walls, [((400, 0), (1100, 0))])
    assert result.walls[0].b == (1000, 0)
