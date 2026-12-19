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
    assert result["version"] == 2 and [i["code"] for i in result["issues"]] == ["NEEDS_CALIBRATION"]
    assert plan["scan"]["format"] == "roomplan" and not plan["scan"]["approximate"]
    assert "source" not in plan and "extraction" not in plan
    assert plan["units"] == "mm" and plan["schema"] == "homebody.plan/1.1"
    assert plan["defaults"]["wallHeight"] == 2700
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


def test_glb_world_space_slice(project):
    from gen_scan_box import box_glb

    client, path, h = project
    data = (FIXTURES / "box.glb").read_bytes()
    assert data == box_glb()
    r = client.post(path + "/scan", headers={**h, "Content-Type": "model/gltf-binary"}, content=data)
    assert r.status_code == 200, r.text
    plan = r.json()["plan"]
    assert plan["scan"]["format"] == "glb" and plan["scan"]["approximate"]
    assert r.json()["warnings"][0]["code"] == "SCAN_APPROXIMATE"
    assert len(plan["rooms"]) == 1 and len(plan["walls"]) == 4
    assert all(w["confidence"] <= 0.5 for w in plan["walls"])
    assert plan["defaults"]["wallHeight"] == 2700
    assert {tuple(p.values()) for p in plan["rooms"][0]["polygon"]} == {
        (60, 60),
        (3940, 60),
        (3940, 2940),
        (60, 2940),
    }
    assert client.get(path, headers=h).json()["plan"] == plan


def test_invalid_meshes(project):
    client, path, h = project
    data = (FIXTURES / "box.glb").read_bytes()
    for bad in [
        b"glTF",
        data[:-1],
        data.replace(b'"count":36', b'"count":99'),
        data.replace(b'"children":[1]', b'"children":[0]'),
        data[:-2] + b"\xff\xff",
        b"v 1 2 3",
    ]:
        assert client.post(path + "/scan", headers=h, content=bad).status_code == 422


def test_obj_quads(project):
    client, path, h = project
    data = b"""# metre units
v 0 0 0
v 4 0 0
v 4 0 3
v 0 0 3
v 0 3 0
v 4 3 0
v 4 3 3
v 0 3 3
f 1 2 6 5
f 2 3 7 6
f 3 4 8 7
f 4 1 5 8
"""
    r = client.post(path + "/scan", headers={**h, "Content-Type": "model/obj"}, content=data)
    plan = r.json()["plan"]
    assert plan["scan"]["approximate"] and len(plan["rooms"]) == 1


def test_browser_upload(project):
    c, path, h = project
    file = ("room.json", ROOM, "application/json")
    url = path + "/scan"
    assert c.post(url, files={"file": file}).status_code == 401
    assert c.post(url, headers=h, files={"file": file, "extra": file}).status_code == 400
    assert c.post(url, headers=h, files={"wrong": file}).status_code == 400
    r = c.post(url, headers=h, files={"file": file})
    assert r.status_code == 200 and r.json()["version"] == 2


def test_scan_caps_for_multipart_and_derived_plan(tmp_path):
    with client_for(make_settings(tmp_path, max_upload_bytes=len(ROOM), max_plan_bytes=100)) as c:
        pid, h = new_project(c)
        url = f"/api/projects/{pid}/scan"
        r = c.post(url, headers=h, files={"file": ("room.json", ROOM)})
        assert r.status_code == 413 and r.json()["error"]["code"] == "UPLOAD_TOO_LARGE"
        r = c.post(url, headers=h, content=ROOM)
        assert r.status_code == 413 and r.json()["error"]["code"] == "PLAN_TOO_LARGE"
        assert c.get(f"/api/projects/{pid}", headers=h).json()["version"] == 1


@pytest.mark.parametrize("bad", [{"story": 1}, {"dimensions": [0, 2, 0]}, {"transform": [0] * 16}])
def test_rejects_mixed_storeys_or_invalid_surface(project, bad):
    c, path, h = project
    room = json.loads(ROOM)
    room["walls"][0].update(bad)
    r = c.post(path + "/scan", headers=h, json=room)
    assert r.status_code == 422 and r.json()["error"]["code"] == "INVALID_SCAN"


def test_archive_expansion_budget(project):
    c, path, h = project
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("metadata.json", b" " * (4 * 1024 * 1024))
        archive.writestr("room.json", ROOM)
    r = c.post(path + "/scan", headers=h, content=buf.getvalue())
    assert r.status_code == 422 and r.json()["error"]["code"] == "SCAN_UNSUPPORTED"


def test_scan_version_bounded(project):
    c, path, h = project
    assert c.post(path + "/scan?version=99999999999999999999", headers=h, content=ROOM).status_code == 422
