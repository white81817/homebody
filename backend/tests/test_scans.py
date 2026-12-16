import io
import json
import zipfile

import pytest
from apiutil import client_for, make_settings, new_project
from conftest import FIXTURES

ROOM = (FIXTURES / "roomplan_2r.json").read_bytes()


@pytest.fixture
def project(tmp_path):
    with client_for(make_settings(tmp_path)) as client:
        pid, headers = new_project(client)
        yield client, f"/api/projects/{pid}", headers


def test_roomplan_saves_metric_plan(project):
    client, path, headers = project
    r = client.post(
        path + "/scan?version=1", headers={**headers, "Content-Type": "application/json"}, content=ROOM
    )
    assert r.status_code == 200, r.text
    result = r.json()
    plan = result["plan"]
    assert result["version"] == 2 and not result["issues"]
    assert plan["scan"]["format"] == "roomplan" and not plan["scan"]["approximate"]
    assert "source" not in plan and "extraction" not in plan
    assert plan["units"] == "mm" and plan["schema"] == "homebody.plan/1"
    assert len(plan["walls"]) == 7 and len(plan["rooms"]) == 2
    assert all(w["height"] == 2700 and w["thickness"] == 120 for w in plan["walls"])
    assert sorted(max(p["x"] for p in room["polygon"]) for room in plan["rooms"]) == [3940, 6940]
    divider = next(w for w in plan["walls"] if w["a"]["x"] == w["b"]["x"] == 4000)
    assert [e["side"] for room in plan["rooms"] for e in room["edges"] if e["wallId"] == divider["id"]] == [
        "right",
        "left",
    ]
    assert len(plan["openings"]) == 5
    door = next(o for o in plan["openings"] if o["wallId"] == divider["id"])
    assert (door["type"], door["offset"], door["width"], door["height"], door["sill"]) == (
        "door",
        1050,
        900,
        2100,
        0,
    )
    window = next(o for o in plan["openings"] if o["width"] == 1800)
    assert (window["type"], window["offset"], window["height"], window["sill"]) == ("window", 1100, 1400, 900)
    assert any(o["type"] == "opening" for o in plan["openings"])
    conflict = client.post(path + "/scan?version=1", headers=headers, content=ROOM)
    assert conflict.status_code == 409 and conflict.json()["error"]["currentVersion"] == 2
    assert client.get(path, headers=headers).json()["plan"] == plan


def test_unplaced_and_nested_columns(project):
    client, path, h = project
    data = json.loads(ROOM)
    surface = data["windows"][0]
    surface["transform"][14] = -4
    t = surface["transform"]
    surface["transform"] = [t[i : i + 4] for i in range(0, 16, 4)]
    data["walls"][1]["dimensions"][2] = 0.2
    data["walls"][1]["dimensions"][1] = 2.6
    result = client.post(path + "/scan", headers=h, json=data).json()
    assert "OPENING_UNATTACHED" in {w["code"] for w in result["warnings"]}
    assert result["plan"]["scan"]["unplacedOpenings"][0]["a"] == {"x": 2900, "y": -2000}
    assert any(w["height"] == 2600 and w["thickness"] == 200 for w in result["plan"]["walls"])


def usdz(room=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("model.usdc", b"binary")
        archive.writestr("metadata.json", b"{}")
        if room:
            archive.writestr("data/CapturedRoom.json", room)
    return buf.getvalue()


def test_usdz_embedded_only(project):
    client, path, h = project
    r = client.post(path + "/scan", headers=h, content=usdz())
    assert r.status_code == 422 and "CapturedRoom JSON" in r.json()["error"]["message"]
    r = client.post(path + "/scan", headers=h, content=usdz(ROOM))
    assert r.json()["version"] == 2 and r.json()["plan"]["scan"]["format"] == "usdz"


@pytest.mark.parametrize(
    "data", [b"PKbad", b"{}", b"invalid", b'{"walls":[{"dimensions":[1,2,3],"transform":[]}]}']
)
def test_rejected_scan_does_not_save(project, data):
    client, path, h = project
    assert client.post(path + "/scan", headers=h, content=data).status_code == 422
    assert client.get(path, headers=h).json()["version"] == 1


def test_auth_and_limits(tmp_path):
    with client_for(make_settings(tmp_path, max_upload_bytes=100)) as c:
        pid, h = new_project(c)
        url = f"/api/projects/{pid}/scan"
        assert c.post(url, content=ROOM).status_code == 401
        assert c.post(url, headers={"X-Edit-Token": "wrong"}, content=ROOM).status_code == 404
        assert c.post(url, headers=h, content=ROOM).status_code == 413
        assert c.post(url, headers=h, content=iter([ROOM])).status_code == 413
        assert c.post(url, headers=h, content=b"").status_code == 400
        assert c.post(url, headers={**h, "Content-Type": "image/png"}, content=ROOM).status_code == 415
