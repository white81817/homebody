from __future__ import annotations

import copy
import json

import pytest
from conftest import SAMPLE_PNG
from pydantic import ValidationError

from app.images import normalize_image
from app.plan import schema as s
from app.plan.validate import output_issues
from app.vision.raw import RawExtraction


def test_legacy_v1_round_trip_preserves_only_user_confirmed_scale(sample_expected) -> None:
    plan = s.PlanV1.model_validate(sample_expected)
    assert plan.schema_ == "homebody.plan/1"
    assert json.loads(plan.to_json()) == sample_expected  # lossless round trip, camelCase
    assert [i.code for i in output_issues(plan)] == ["NEEDS_CALIBRATION"]
    plan.source.scale_method = "user_calibration"
    assert output_issues(s.PlanV1.model_validate_json(plan.to_json())) == []


def test_json_uses_camel_case_and_schema_key(sample_expected) -> None:
    assert sample_expected["schema"] == "homebody.plan/1"
    assert "wallId" in sample_expected["openings"][0]
    assert "mmPerPx" in sample_expected["source"]["transform"]


def _mutate(base: dict, fn) -> dict:
    d = copy.deepcopy(base)
    fn(d)
    return d


@pytest.mark.parametrize(
    "mutation, needle",
    [
        (lambda d: d["walls"].append(copy.deepcopy(d["walls"][0])), "duplicate id"),
        (lambda d: d["openings"][0].update(wallId="nope"), "unknown wall"),
        (lambda d: d["walls"][0].update(thickness=20), "greater than or equal to 50"),
        (lambda d: d["walls"][0]["b"].update(x=50), "shorter than 100"),
        (lambda d: d["openings"][0].update(width=0), "greater than 0"),
        (lambda d: d["openings"][0].update(sill=-1), "greater than or equal to 0"),
        (lambda d: d.update(schema="homebody.plan/2"), "homebody.plan/1"),
        (lambda d: d.update(units="cm"), "'mm'"),
        (lambda d: d.update(extra=1), "Extra inputs"),
        (lambda d: d["walls"][0]["a"].update(x=10**9), "less than or equal"),
        (lambda d: d["rooms"][0].update(polygon=d["rooms"][0]["polygon"][:2]), "at least 3"),
        (lambda d: d["rooms"][0].update(edges=[None]), "one entry per polygon edge"),
        (lambda d: d["source"]["transform"].update(mmPerPx=0), "greater than 0"),
        (lambda d: d["openings"][0].update(type="portal"), "door"),
    ],
)
def test_structural_validation_rejects(sample_expected, mutation, needle) -> None:
    with pytest.raises(ValidationError) as e:
        s.PlanV1.model_validate(_mutate(sample_expected, mutation))
    assert needle in str(e.value)


def test_non_finite_numbers_rejected(sample_expected) -> None:
    d = _mutate(sample_expected, lambda d: d["source"].update(scaleConfidence=float("nan")))
    with pytest.raises(ValidationError):
        s.PlanV1.model_validate(d)


def test_output_issues_catch_geometric_problems(sample_expected) -> None:
    def bad(d: dict) -> None:
        d["openings"][0]["offset"] = 3000  # W1 on a 3600 wall, width 1800 → out of wall
        d["openings"][1]["height"] = 2900  # sill 900 + 2900 > 3000 wall height
        d["rooms"][0]["polygon"] = [
            {"x": 100, "y": 100},
            {"x": 3000, "y": 3000},
            {"x": 3000, "y": 100},
            {"x": 100, "y": 3000},
        ]
        d["rooms"][0].pop("edges", None)
        d["rooms"][1]["polygon"] = [{"x": 0, "y": 0}, {"x": 500, "y": 0}, {"x": 500, "y": 500}]
        d["extraction"]["needsCalibration"] = True

    plan = s.PlanV1.model_validate(_mutate(sample_expected, bad))  # still a saveable draft
    got = {i.code for i in output_issues(plan)}
    assert got == {
        "OPENING_OUT_OF_WALL",
        "OPENING_TOO_TALL",
        "ROOM_NOT_SIMPLE",
        "ROOM_TOO_SMALL",
        "NEEDS_CALIBRATION",
    }


def test_empty_plan_is_valid() -> None:
    plan = s.empty_plan("abcdefgh", "x", "2026-01-01T00:00:00Z")
    assert output_issues(plan) == []
    assert json.loads(plan.to_json())["walls"] == []


def test_json_schema_export_is_in_sync() -> None:
    from export_schema import build_outputs

    outputs = build_outputs()
    for path, content in outputs.items():
        assert path.exists(), f"{path} missing — run scripts/export_schema.py"
        assert path.read_text() == content, f"{path} is stale — run scripts/export_schema.py"


def test_json_schema_has_plan_definitions() -> None:
    schema = s.PlanV1.model_json_schema(by_alias=True)
    assert schema["properties"]["schema"]["enum"] == ["homebody.plan/1", s.SCHEMA_ID]
    for name in ("Wall", "Opening", "Room", "RoomEdge", "Source", "Extraction"):
        assert name in schema["$defs"]
    assert "wallId" in schema["$defs"]["Opening"]["properties"]


# --- committed sample fixture -------------------------------------------


def test_committed_png_hash_matches_mock_index(sample_expected) -> None:
    prepared = normalize_image(SAMPLE_PNG.read_bytes(), max_pixels=40_000_000, max_edge=2048)
    index = json.loads((SAMPLE_PNG.parent / "mock_index.json").read_text())
    assert index[prepared.sha256] == "sample_2r2l.raw.json"
    assert sample_expected["extraction"]["imageSha256"] == prepared.sha256
    assert (prepared.width, prepared.height) == (1260, 1200)


def test_sample_raw_is_valid(sample_raw_dict) -> None:
    raw = RawExtraction.model_validate(sample_raw_dict)
    assert len(raw.walls) == 11
    assert {r.name for r in raw.rooms} >= {"主臥室", "臥室", "客廳", "餐廳", "廚房", "衛浴", "玄關", "陽台"}


def test_sample_dimension_chains_close() -> None:
    import sample_spec as spec

    def total(side: str, off: int) -> int:
        return sum(int(t.replace(",", "")) for t, _a, _b, sd, o in spec.DIMENSIONS if sd == side and o == off)

    overall = {t: int(t.replace(",", "")) for t, *_ in spec.DIMENSIONS}
    assert total("top", 65) == overall["9,600"] == 9600
    assert total("left", 65) == overall["8,400"] == 8400
    assert total("bottom", 65) == 9600


def test_furniture_snapshot_and_unique_instance_ids(sample_expected):
    item = dict(
        id="f1",
        catalogId="ikea-billy",
        at=dict(x=510, y=320),
        rotation=15,
        size=dict(w=800, d=280, h=2020),
        elevation=100,
    )
    sample_expected["furniture"] = [item, dict(item, id="f2")]
    assert json.loads(s.PlanV1.model_validate(sample_expected).to_json()) == sample_expected
    for bad in [
        dict(id="w1"),
        dict(size=dict(w=0, d=1, h=1)),
        dict(catalogId=""),
        dict(rotation=float("inf")),
    ]:
        sample_expected["furniture"] = [{**item, **bad}]
        with pytest.raises(ValidationError):
            s.PlanV1.model_validate(sample_expected)
