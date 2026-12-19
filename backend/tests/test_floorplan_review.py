import io
import math

import pytest
from apiutil import CountingProvider, client_for, make_settings, new_project, upload
from helpers import codes, run
from PIL import Image
from test_reconstruction import ScriptedProvider, wait_job

from app.plan.review import PING_M2, area_m2
from app.plan.validate import output_issues


def rectangle(x, width=800):
    points = [dict(x=u, y=v) for u, v in [(x, 50), (x + width, 50), (x + width, 850), (x, 850)]]
    return [
        dict(a=a, b=b, thickness_px=20, kind="exterior")
        for a, b in zip(points, points[1:] + points[:1], strict=True)
    ]


@pytest.mark.parametrize(
    "labels,expected",
    [
        (["權狀坪數 67.76坪", "主建物 60 m²", "室內坪數 15坪"], 15 * PING_M2),
        (["主建物 60 m²"], 60),
        (["67.76坪"], 67.76 * PING_M2),
        (["權狀坪數：67.76"], 67.76 * PING_M2),
    ],
)
def test_area_suggestion(labels, expected):
    p = run(dict(walls=rectangle(100), area_labels=labels)).plan
    assert p.extraction.area_labels == labels
    assert p.extraction.scale_suggestion.mm_per_px == pytest.approx(math.sqrt(expected * 1e6 / (780**2)))
    assert p.extraction.scale_suggestion.implied_interior_m2 == pytest.approx(expected)
    assert p.extraction.needs_calibration
    assert "ROOM_NOT_SPLIT" in codes(p)
    warning = next(w for w in p.extraction.warnings if w.code == "ROOM_NOT_SPLIT")
    assert warning.refs == [p.rooms[0].id] and "房間未分割" in warning.message


def test_dashed_split_and_room_hint():
    divider = dict(
        a=dict(x=500, y=50), b=dict(x=500, y=850), kind="partition", style="dashed", thickness_px=10
    )
    cross = dict(a=dict(x=100, y=450), b=dict(x=900, y=450), thickness_px=10)
    label = dict(name="客廳", label_at=dict(x=200, y=200), area_ping=5)
    p = run(
        dict(walls=[*rectangle(100), divider, cross], rooms=[label], area_labels=["權狀坪數 67.76坪"])
    ).plan
    dashed = [w for w in p.walls if w.style == "dashed"]
    assert len(dashed) == 2 and all(w.needs_review for w in dashed)
    assert len(p.rooms) == 4 and "ROOM_NOT_SPLIT" not in codes(p)
    assert "DASHED_PARTITIONS_REVIEW" in codes(p)
    s = p.extraction.scale_suggestion
    assert s.room_ids == [p.rooms[0].id]
    assert s.mm_per_px == pytest.approx(10 * math.sqrt(5 * PING_M2 / area_m2(p.rooms[0])))
    assert s.implied_interior_m2 == pytest.approx(20 * PING_M2)


@pytest.mark.parametrize("name", ["陽台", "工作陽臺"])
def test_include_balcony_in_scale_only(name):
    divider = dict(a=dict(x=700, y=50), b=dict(x=700, y=850), thickness_px=10)
    balcony = dict(name=name, label_at=dict(x=800, y=200))
    p = run(dict(walls=[*rectangle(100), divider], rooms=[balcony], area_labels=["室內15坪（含陽台）"])).plan
    assert p.extraction.scale_suggestion.mm_per_px == pytest.approx(
        10 * math.sqrt(15 * PING_M2 / sum(map(area_m2, p.rooms)))
    )
    assert "ROOM_NOT_SPLIT" in codes(p)
    divider["a"]["x"] = divider["b"]["x"] = 500
    assert "ROOM_NOT_SPLIT" not in codes(run(dict(walls=[*rectangle(100), divider], rooms=[balcony])).plan)


@pytest.mark.parametrize(
    "raw",
    [
        dict(walls=rectangle(50, 400) + rectangle(700, 400)),
        dict(rooms=[dict(name=name, label_at=dict(x=x, y=500)) for name, x in [("A1", 300), ("A2", 900)]]),
    ],
)
def test_unit_heuristics(raw):
    plan = run(raw).plan
    assert "MULTI_UNIT" in codes(plan)
    assert len(plan.extraction.unit_candidates) == 2
    assert output_issues(plan)[0].code == "MULTI_UNIT"


def test_crop_uses_stored_pixels_and_replays_in_original_coordinates(tmp_path):
    crop = dict(x=100, y=50, width=1000, height=950)
    provider = CountingProvider(
        [
            dict(unit_candidates=[dict(label="A1", bbox=crop), dict(label="A2", bbox=dict(crop, x=200))]),
            dict(walls=rectangle(100)),
        ]
    )
    images = []
    extract = provider.extract

    async def capture(image, **kwargs):
        images.append(image)
        return await extract(image, **kwargs)

    provider.extract = capture
    model = ScriptedProvider({"geometry": {"overallConfidence": 0.8}, "blenderScript": "import bpy\n"})
    with client_for(make_settings(tmp_path), provider=provider, reconstruction_provider=model) as client:
        pid, h = new_project(client)
        upload(client, pid, h)
        url = f"/api/projects/{pid}/extract"
        first = client.post(url, headers=h).json()
        assert first["plan"]["extraction"]["unitCandidates"][0]["bbox"] == crop
        assert client.post(url, headers=h, json={"crop": dict(crop, x=500)}).status_code == 422
        second = client.post(url, headers=h, json={"crop": crop}).json()
        assert len(images) == 2 and (images[1].width, images[1].height) == (1000, 950)
        assert (
            Image.open(io.BytesIO(images[0].png)).crop((100, 50, 1100, 1000)).tobytes()
            == Image.open(io.BytesIO(images[1].png)).tobytes()
        )
        source = second["plan"]["source"]
        assert source["crop"] == crop and source["transform"]["originPx"] == {"x": 200, "y": 100}
        assert "unitCandidates" not in second["plan"]["extraction"]
        replay = client.post(url, headers=h, json={"units": "mm"}).json()
        assert replay["replayed"] and replay["plan"]["source"] == source and len(images) == 2
        assert client.post(url, headers=h, json={"crop": crop, "units": "mm"}).json()["replayed"]
        assert client.post(url, headers=h, json={"crop": crop}).json()["cached"]
        calibration = {"a": {"x": 200, "y": 100}, "b": {"x": 1000, "y": 100}, "lengthMm": 8000}
        final = client.post(url, headers=h, json={"calibration": calibration}).json()["plan"]
        project = f"/api/projects/{pid}"
        client.put(project, headers=h, json={"version": 1, "plan": final}).raise_for_status()
        job = client.post(project + "/model3d", headers=h).json()
        assert wait_job(client, pid, h, job["id"])["status"] == "succeeded"
        assert model.requests[0].frames[0].data == images[1].png


def test_model_requires_saved_geometry_and_confirmation(tmp_path):
    with client_for(make_settings(tmp_path)) as client:
        pid, h = new_project(client)
        upload(client, pid, h)
        url = f"/api/projects/{pid}"
        plan = client.post(url + "/extract", headers=h).json()["plan"]

        def reject(code, body=None):
            r = client.post(url + "/model3d", headers=h, json=body)
            assert r.status_code == 409 and r.json()["error"]["code"] == code
            assert client.get(url + "/jobs", headers=h).json() == []

        reject("PLAN_EMPTY")
        reject("PLAN_EMPTY", {"plan": plan})
        plan["extraction"]["needsCalibration"] = False
        client.put(url, headers=h, json={"version": 1, "plan": plan}).raise_for_status()
        reject("SCALE_NOT_CONFIRMED")
        plan["source"]["scaleMethod"] = "user_area"
        client.put(url, headers=h, json={"version": 2, "plan": plan}).raise_for_status()
        reject("SCALE_NOT_CONFIRMED", {"plan": dict(plan, source=None)})
        assert client.post(url + "/model3d", headers=h).status_code == 202


@pytest.mark.parametrize("name", [None, "管道間", "儲藏"])
def test_exterior_box(name):
    walls = rectangle(100, 578)
    for a, b in [((678, 361), (743, 361)), ((678, 396), (743, 396)), ((736, 361), (736, 396))]:
        walls.append(dict(a=dict(x=a[0], y=a[1]), b=dict(x=b[0], y=b[1]), thickness_px=10))
    rooms = [dict(name=name, label_at=dict(x=710, y=378))] if name else []
    p = run(dict(walls=walls, rooms=rooms)).plan
    assert len(p.rooms) == (2 if name == "儲藏" else 1)
    assert len(p.walls) == (9 if name == "儲藏" else 6)
    assert "DANGLING_WALL" not in codes(p)


def test_protrusion_on_incomplete_exterior():
    walls = [dict(a=dict(x=678, y=100), b=dict(x=678, y=552), thickness_px=20, kind="exterior")]
    for a, b in [((678, 361), (743, 361)), ((678, 396), (743, 396)), ((736, 361), (736, 396))]:
        walls.append(dict(a=dict(x=a[0], y=a[1]), b=dict(x=b[0], y=b[1]), thickness_px=10))
    p = run(dict(walls=walls)).plan
    assert not p.rooms
    assert len(p.walls) == 3
    assert all(w.a.x == w.b.x for w in p.walls)
