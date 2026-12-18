import pytest
from apiutil import CountingProvider, client_for, make_settings, new_project, upload

from app.plan.review import PING_M2, area_m2
from app.plan.schema import PlanV1


@pytest.fixture
def extraction(tmp_path):
    fake = CountingProvider()
    with client_for(make_settings(tmp_path), provider=fake) as client:
        pid, h = new_project(client)
        upload(client, pid, h)

        def extract(**body):
            return client.post(f"/api/projects/{pid}/extract", headers=h, json=body)

        yield fake, extract


def test_area_replay(extraction):
    fake, extract = extraction
    fake.sample["furniture"] = [dict(kind="sofa", center=dict(x=330, y=320), width_px=180, depth_px=80)]
    baseline = PlanV1.model_validate(extract().json()["plan"])
    assert baseline.extraction.needs_calibration
    assert not any(w.code.startswith("AREA_SCALE") for w in baseline.extraction.warnings)
    data = extract(indoorPing=22.78).json()
    assert data["replayed"]
    plan = PlanV1.model_validate(data["plan"])
    assert any(r.name == "陽台" for r in plan.rooms)
    assert sum(map(area_m2, plan.rooms)) == pytest.approx(22.78 * PING_M2, rel=0.01)
    assert plan.source.scale_method == "user_area"
    assert plan.source.scale_confidence == 1
    assert not plan.extraction.needs_calibration
    assert all(i["code"] != "NEEDS_CALIBRATION" for i in data["issues"])
    assert plan.extraction.warnings[0].code == "AREA_SCALE_APPLIED"
    k = plan.source.transform.mm_per_px
    factor = k / baseline.source.transform.mm_per_px
    assert plan.walls[0].b.x == pytest.approx(baseline.walls[0].b.x * factor, abs=10)
    assert plan.furniture[0].size.w == pytest.approx(baseline.furniture[0].size.w * factor, abs=1)
    assert plan.furniture[0].at.x == pytest.approx(baseline.furniture[0].at.x * factor, abs=1)
    title = extract(titlePing=34, publicRatioPct=33).json()
    assert title["plan"]["source"]["transform"]["mmPerPx"] == pytest.approx(k)
    assert "權狀 34" in title["plan"]["extraction"]["warnings"][0]["message"]
    assert fake.calls == 1


@pytest.mark.parametrize(
    "body",
    [
        dict(indoorPing=-1),
        dict(indoorPing=0),
        dict(indoorPing=501),
        dict(titlePing=801, publicRatioPct=0),
        dict(titlePing=34, publicRatioPct=80),
        dict(titlePing=34, publicRatioPct=-1),
        dict(titlePing=34),
        dict(publicRatioPct=0),
        dict(indoorPing=20, titlePing=34, publicRatioPct=33),
    ],
)
def test_invalid(extraction, body):
    fake, extract = extraction
    assert extract(**body).status_code == 422
    assert fake.calls == 0


@pytest.mark.parametrize("ping,code", [(20, "AREA_SCALE_NO_ROOMS"), (0.001, "AREA_SCALE_OUT_OF_RANGE")])
def test_fallback(extraction, ping, code):
    fake, extract = extraction
    if code == "AREA_SCALE_NO_ROOMS":
        fake.sample["walls"] = fake.sample["walls"][:2]
    original = extract().json()["plan"]
    plan = extract(indoorPing=ping).json()["plan"]
    assert plan["source"] == original["source"]
    assert plan["extraction"]["warnings"][0]["code"] == code
