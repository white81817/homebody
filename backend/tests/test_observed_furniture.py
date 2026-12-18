import itertools
import json

import pytest
from helpers import calibration_for_sample, run

from app.catalog import SEED, Catalog, CatalogItem
from app.db import Database
from app.plan import schema as s
from app.plan.furniture_match import FurnitureObservation, match_catalog_item, place_observed_furniture
from app.plan.rectify import FinalWall
from app.reconstruction.base import RoomGeometry, output_json_schema
from app.reconstruction.to_plan import _closing_wall, geometry_to_plan
from app.vision.base import raw_json_schema
from app.vision.raw import RawExtraction, bounds_errors, translate


@pytest.mark.parametrize(
    "kind,expected",
    [
        ("sofa", "sofa-2"),
        ("bed", "bed-double"),
        ("dining table", "dining-4"),
        ("king_bed", "bed-king"),
        ("壁掛電視 75 吋", "screen-75"),
        ("左貴妃", "sofa-left"),
        ("右貴妃", "sofa-l"),
        ("wall_mirror", "entry-mirror"),
        ("sectional", "sofa-l"),
        ("L型沙發", "sofa-l"),
        ("茶几", "coffee-table"),
        ("tv_stand", "tv-console"),
        ("bed_single", "bed-single"),
        ("雙人床", "bed-double"),
        ("queen_bed", "bed-queen"),
        ("床頭櫃", "nightstand"),
        ("closet", "wardrobe"),
        ("vanity", "basin"),
        ("stove", "kitchen-counter"),
        ("書桌", "desk"),
        ("鞋櫃", "shoe-cabinet"),
        ("washer", "washer"),
        ("餐桌", "dining-4"),
        ("office_chair", "office-chair"),
        ("refrigerator", "fridge"),
        ("cabinet", "storage"),
    ],
)
def test_match(kind, expected):
    assert match_catalog_item(FurnitureObservation(kind, 0, 0)).id == expected


def test_catalog_subset_and_size():
    items = [CatalogItem.model_validate(i) for i in json.loads(SEED.read_text())]
    sofa = FurnitureObservation("unknown", 0, 0, label="沙發", width_mm=2400, depth_mm=90000)
    assert match_catalog_item(sofa).id == "sofa-3"
    assert match_catalog_item(sofa, []) is None
    subset = [i for i in items if i.id == "sofa-2"]
    result = place_observed_furniture([sofa, sofa], subset, existing_ids=["f1", "f3"])
    assert [f.id for f in result] == ["f2", "f4"]
    assert result[0].catalog_id == "sofa-2"
    assert result[0].size.d == subset[0].depth_mm
    assert not place_observed_furniture(
        [FurnitureObservation(k, 0, 0) for k in ("rug", "unknown", "floor_lamp")]
    )


def floorplan(*kinds):
    xs = [150, 600, 950]
    lines = [((x, 150), (x, 500)) for x in xs] + [((150, y), (950, y)) for y in (150, 500)]
    return RawExtraction.model_validate(
        dict(
            walls=[dict(a=dict(x=a, y=b), b=dict(x=c, y=d), thickness_px=12) for (a, b), (c, d) in lines],
            furniture=[
                dict(kind=k, center=dict(x=x, y=300), width_px=180, depth_px=90, rotation_deg=90)
                for k, x in zip(kinds, [350, 750], strict=False)
            ],
        )
    )


@pytest.mark.parametrize(
    "kind,name,room_type",
    [
        ("sofa", "客廳", "living"),
        ("dining_table", "餐廳", "dining"),
        ("流理台", "廚房", "kitchen"),
        ("馬桶", "衛浴", "bathroom"),
        ("desk", "書房", "study"),
        ("piano", "書房", "study"),
        ("wall_tv", "客廳", "living"),
        ("crib", "主臥室", "bedroom"),
        ("laundry_sink", "工作陽台", "balcony"),
        ("洗衣機", "工作陽台", "balcony"),
        ("shoe_cabinet", "玄關", "entrance"),
    ],
)
def test_inference(kind, name, room_type):
    plan = run(floorplan(kind), calibration=calibration_for_sample()).plan
    assert [(r.name, r.type) for r in plan.rooms] == [(name, room_type), ("未命名空間", "other")]
    assert [w.refs for w in plan.extraction.warnings if w.code == "UNLABELED_ROOM"] == [["r2"]]
    f = plan.furniture[0]
    assert (f.at.x, f.at.y, f.rotation) == (2000, 1500, 90)
    if kind == "sofa":
        assert (f.size.w, f.size.d) == (1800, 900)


def test_bedrooms_and_labels():
    raw = floorplan("bed", "bed_single")
    plan = run(raw, calibration=calibration_for_sample()).plan
    assert [(r.name, r.type) for r in plan.rooms] == [("主臥室", "bedroom"), ("臥室", "bedroom")]
    assert not any(w.code == "UNLABELED_ROOM" for w in plan.extraction.warnings)
    assert translate(raw, 30, 10).furniture[0].center.t() == (380, 310)
    assert any("furniture" in e for e in bounds_errors(raw, 300, 500))
    data = raw.model_dump()
    data["rooms"] = [dict(name="書房", label_at=dict(x=350, y=300))]
    assert run(data, calibration=calibration_for_sample()).plan.rooms[0].name == "書房"


def test_compatibility(sample_raw_dict):
    assert run(sample_raw_dict).plan == run(dict(sample_raw_dict, furniture=[])).plan
    assert "furniture" in raw_json_schema()["properties"]
    assert "furniture" in output_json_schema()["properties"]["geometry"]["properties"]


@pytest.mark.parametrize("closed", [True, False])
def test_reconstruction(closed):
    pts = [(1000, -500), (1000, 2500), (5000, 2500), (5000, -500)]
    if closed:
        pts.append(pts[0])
    geo = RoomGeometry.model_validate(
        dict(
            overallConfidence=0.7,
            walls=[
                dict(a=dict(x=a, y=b), b=dict(x=c, y=d), heightMm=2800, thicknessMm=140)
                for (a, b), (c, d) in itertools.pairwise(pts)
            ],
            furniture=[dict(kind="sofa", x=3, y=1, widthMm=1800, rotationDeg=180)],
        )
    )
    info = s.ReconstructionInfo(
        job_id="j1",
        input="photos",
        provider="mock",
        model="m",
        at="t",
        frame_count=1,
        confidence=0.5,
        blender="none",
    )
    plan = geometry_to_plan(geo, s.empty_plan("p1", "x", "t"), "t", info)
    assert len(plan.walls) == 4 and len(plan.rooms) == 1
    assert plan.walls[-1].height == 2800 and plan.walls[-1].thickness == 140
    assert any(
        w.code == "RECONSTRUCTION_NOTE" and "第四面推估牆" in w.message for w in plan.scan.warnings
    ) == (not closed)
    f = plan.furniture[0]
    assert (f.at.x, f.at.y, f.rotation, f.size.w) == (2000, 1500, 180, 1800)


def test_live_catalog_excludes_retired_items(tmp_path):
    catalog = Catalog(Database(tmp_path / "db"))
    catalog.seed()
    obs = FurnitureObservation("沙發", 10, 10, width_mm=1700)
    assert match_catalog_item(obs, catalog).id == "sofa-2"
    catalog.upsert([], retire=["sofa-2"])
    assert match_catalog_item(obs, catalog).id == "sofa-3"
    catalog.upsert([], retire=["sofa-3"])
    assert not place_observed_furniture([obs], catalog)


@pytest.mark.parametrize(
    "extra",
    [
        [((0, 0), (-1000, 0))],
        [((6000, 0), (7000, 0)), ((7000, 0), (7000, 1000)), ((7000, 1000), (6000, 0))],
    ],
)
def test_no_closure_for_branches_or_disconnected_cycles(extra):
    edges = [((0, 3000), (0, 0)), ((0, 0), (4000, 0)), ((4000, 0), (4000, 3000))]
    walls = [FinalWall(f"w{i}", a, b, 120, "interior") for i, (a, b) in enumerate(edges + extra)]
    assert _closing_wall(walls) is None


def test_explicit_variants_and_elevation():
    assert match_catalog_item(FurnitureObservation("bed", 0, 0, label="king_bed")).id == "bed-king"
    assert match_catalog_item(FurnitureObservation("sofa", 0, 0, width_mm=2880)).id == "sofa-4"
    screen, light = place_observed_furniture(
        [FurnitureObservation("wall_tv", 0, 0, width_mm=1450), FurnitureObservation("pendant", 0, 0)]
    )
    assert (screen.catalog_id, screen.elevation) == ("screen-65", 800)
    assert light.elevation == 1550
