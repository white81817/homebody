"""End-to-end API tests with the mock provider (no network)."""

from __future__ import annotations

import io
import threading

import pytest
from apiutil import client_for, make_settings, new_project, png_bytes, upload
from helpers import openings_by_key, rooms_by_name, wall_set
from PIL import Image

from app.db import Database


@pytest.fixture
def settings(tmp_path):
    return make_settings(tmp_path)


@pytest.fixture
def client(settings):
    with client_for(settings) as c:
        yield c


def test_health_and_config(client) -> None:
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "db": True, "storage": True}
    assert r.headers["x-request-id"]
    cfg = client.get("/api/config").json()
    assert cfg["provider"] == "mock"
    assert cfg["schemaId"] == "homebody.plan/1.1"
    assert cfg["limits"]["maxUploadBytes"] == 15 * 1024 * 1024
    assert cfg["accessCodeRequired"] is False


def test_full_flow_sample_upload_extract_save_reload(client, sample_expected) -> None:
    pid, h = new_project(client, "我的家")
    # new project: empty plan, no image
    p = client.get(f"/api/projects/{pid}", headers=h).json()
    assert p["version"] == 1 and p["plan"]["walls"] == [] and "image" not in p
    assert p["plan"]["schema"] == "homebody.plan/1.1"

    r = upload(client, pid, h)
    assert r.status_code == 200, r.text
    img = r.json()
    assert (img["width"], img["height"]) == (1260, 1200)
    assert img["sha256"] == sample_expected["extraction"]["imageSha256"]

    r = client.post(f"/api/projects/{pid}/extract", headers=h)
    assert r.status_code == 200, r.text
    ex = r.json()
    assert ex["needsCalibration"] is True and ex["warnings"] == []
    assert [i["code"] for i in ex["issues"]] == ["NEEDS_CALIBRATION"]
    assert ex["cached"] is False and ex["replayed"] is False
    plan = ex["plan"]
    assert plan["id"] == pid and plan["name"] == "我的家"
    assert plan["extraction"]["provider"] == "mock"
    assert wall_set(plan["walls"]) == wall_set(sample_expected["walls"])
    assert rooms_by_name(plan["rooms"]) == rooms_by_name(sample_expected["rooms"])
    assert openings_by_key(plan) == openings_by_key(sample_expected)

    # extraction does not overwrite the saved plan until the client saves
    assert client.get(f"/api/projects/{pid}", headers=h).json()["plan"]["walls"] == []

    r = client.put(f"/api/projects/{pid}", headers=h, json={"version": 1, "plan": plan})
    assert r.status_code == 200, r.text
    assert r.json() == {"version": 2, "issues": ex["issues"]}
    got = client.get(f"/api/projects/{pid}", headers=h).json()
    assert got["version"] == 2 and got["hasExtraction"] is True
    assert rooms_by_name(got["plan"]["rooms"]) == rooms_by_name(sample_expected["rooms"])

    # the normalised image is served privately
    r = client.get(f"/api/projects/{pid}/image", headers=h)
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert "no-store" in r.headers["cache-control"]
    assert Image.open(io.BytesIO(r.content)).size == (1260, 1200)


def test_second_extract_is_cached(client) -> None:
    pid, h = new_project(client)
    upload(client, pid, h)
    assert client.post(f"/api/projects/{pid}/extract", headers=h).json()["cached"] is False
    assert client.post(f"/api/projects/{pid}/extract", headers=h).json()["cached"] is True


def test_calibration_and_units_replay_without_provider_call(client, settings) -> None:
    pid, h = new_project(client)
    upload(client, pid, h)
    first = client.post(f"/api/projects/{pid}/extract", headers=h).json()
    calib = {"a": {"x": 150, "y": 150}, "b": {"x": 1110, "y": 150}, "lengthMm": 9600}
    r = client.post(f"/api/projects/{pid}/extract", headers=h, json={"calibration": calib})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["replayed"] is True
    assert body["plan"]["source"]["scaleMethod"] == "user_calibration"
    assert body["plan"]["source"]["transform"]["originPx"] == first["plan"]["source"]["transform"]["originPx"]
    assert wall_set(body["plan"]["walls"]) == wall_set(first["plan"]["walls"])
    # double the length → everything doubles (pixel observations were replayed)
    calib2 = {**calib, "lengthMm": 19200}
    body2 = client.post(f"/api/projects/{pid}/extract", headers=h, json={"calibration": calib2}).json()
    assert max(w["b"]["x"] for w in body2["plan"]["walls"]) == 19200
    # replay never charged a provider call
    db = Database(settings.db_path)
    assert db.usage("project", pid) == 1
    # too-short calibration rejected
    bad = {**calib, "b": {"x": 155, "y": 150}}
    r = client.post(f"/api/projects/{pid}/extract", headers=h, json={"calibration": bad})
    assert r.status_code == 422 and r.json()["error"]["code"] == "CALIBRATION_TOO_SHORT"


def test_extract_without_image(client) -> None:
    pid, h = new_project(client)
    r = client.post(f"/api/projects/{pid}/extract", headers=h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "NO_IMAGE"


def test_mock_fails_explicitly_on_unknown_image(client) -> None:
    pid, h = new_project(client)
    assert upload(client, pid, h, png_bytes()).status_code == 200
    r = client.post(f"/api/projects/{pid}/extract", headers=h)
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "MOCK_UNKNOWN_IMAGE" and err["requestId"]


def test_mock_fallback_sample_for_demos(tmp_path) -> None:
    with client_for(make_settings(tmp_path, mock_fallback_sample=True)) as c:
        pid, h = new_project(c)
        upload(c, pid, h, png_bytes(1260, 1200))
        r = c.post(f"/api/projects/{pid}/extract", headers=h)
        assert r.status_code == 200 and len(r.json()["plan"]["rooms"]) == 7


# --- auth -----------------------------------------------------------------


def test_every_project_route_requires_the_edit_token(client) -> None:
    pid, h = new_project(client)
    other_pid, other_h = new_project(client)
    upload(client, pid, h)
    routes = [
        ("get", f"/api/projects/{pid}", None),
        ("put", f"/api/projects/{pid}", {"version": 1, "plan": {}}),
        ("delete", f"/api/projects/{pid}", None),
        ("get", f"/api/projects/{pid}/image", None),
        ("post", f"/api/projects/{pid}/extract", None),
    ]
    for method, url, body in routes:
        kw = {"json": body} if body is not None else {}
        r = getattr(client, method)(url, **kw)
        assert r.status_code == 401, (method, url)
        r = getattr(client, method)(url, headers={"X-Edit-Token": "wrong"}, **kw)
        assert r.status_code == 404, (method, url)
        r = getattr(client, method)(url, headers=other_h, **kw)  # another owner's token
        assert r.status_code == 404, (method, url)
    r = upload(client, pid, other_h)
    assert r.status_code == 404
    # unknown project and wrong token are indistinguishable
    assert client.get("/api/projects/doesnotexist1", headers=h).status_code == 404
    assert client.get(f"/api/projects/{other_pid}", headers=other_h).status_code == 200


def test_token_is_stored_hashed(client, settings) -> None:
    pid, h = new_project(client)
    row = Database(settings.db_path).get_project(pid)
    assert h["X-Edit-Token"] not in row["edit_token_hash"]
    assert len(row["edit_token_hash"]) == 64


def test_access_code_gates_creation(tmp_path) -> None:
    with client_for(make_settings(tmp_path, access_code="invite-2026")) as c:
        assert c.post("/api/projects", json={}).status_code == 403
        assert c.post("/api/projects", json={}, headers={"X-Access-Code": "nope"}).status_code == 403
        ok = c.post("/api/projects", json={}, headers={"X-Access-Code": "invite-2026"})
        assert ok.status_code == 201
        assert c.get("/api/config").json()["accessCodeRequired"] is True


def test_project_creation_rate_limited(tmp_path) -> None:
    with client_for(make_settings(tmp_path, create_projects_per_hour_per_ip=3)) as c:
        for _ in range(3):
            assert c.post("/api/projects", json={}).status_code == 201
        r = c.post("/api/projects", json={})
        assert r.status_code == 429 and r.headers["retry-after"]


# --- saves ----------------------------------------------------------------


def test_save_conflict_returns_409_with_current_version(client) -> None:
    pid, h = new_project(client)
    plan = client.get(f"/api/projects/{pid}", headers=h).json()["plan"]
    assert client.put(f"/api/projects/{pid}", headers=h, json={"version": 1, "plan": plan}).status_code == 200
    r = client.put(f"/api/projects/{pid}", headers=h, json={"version": 1, "plan": plan})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "VERSION_CONFLICT"
    assert r.json()["error"]["currentVersion"] == 2


def test_concurrent_saves_from_same_version_one_wins(settings) -> None:
    db = Database(settings.db_path)
    db.create_project("proj00001", "x", "h" * 64, "{}", "t")
    results: list[int | None] = []
    barrier = threading.Barrier(8)

    def worker(i: int) -> None:
        barrier.wait()
        results.append(db.save_plan("proj00001", 1, f'{{"n":{i}}}', "x", "t"))

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results, key=lambda v: v or 0) == [None] * 7 + [2]
    assert db.get_project("proj00001")["version"] == 2


def test_save_validates_plan(client, sample_expected) -> None:
    pid, h = new_project(client)
    plan = dict(sample_expected, id=pid)
    plan["openings"] = [dict(plan["openings"][0], wallId="missing")]
    r = client.put(f"/api/projects/{pid}", headers=h, json={"version": 1, "plan": plan})
    assert r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION_ERROR"
    r = client.put(f"/api/projects/{pid}", headers=h, json={"version": 1, "plan": sample_expected})
    assert r.status_code == 422 and r.json()["error"]["code"] == "PLAN_ID_MISMATCH"


def test_save_draft_with_issues_is_allowed_and_reports_them(client, sample_expected) -> None:
    pid, h = new_project(client)
    plan = dict(sample_expected, id=pid)
    plan["extraction"] = dict(plan["extraction"], needsCalibration=True)
    r = client.put(f"/api/projects/{pid}", headers=h, json={"version": 1, "plan": plan})
    assert r.status_code == 200
    assert [i["code"] for i in r.json()["issues"]] == ["NEEDS_CALIBRATION"]


def test_oversized_json_body_rejected(tmp_path) -> None:
    with client_for(make_settings(tmp_path, max_plan_bytes=2000)) as c:
        pid, h = new_project(c)
        r = c.put(
            f"/api/projects/{pid}",
            headers={**h, "Content-Type": "application/json"},
            content=b"{" + b" " * 5000 + b"}",
        )
        assert r.status_code == 413


# --- uploads --------------------------------------------------------------


def test_upload_rejects_wrong_content_type(client) -> None:
    pid, h = new_project(client)
    r = upload(client, pid, h, b"%PDF-1.7 ...", ctype="application/pdf")
    assert r.status_code == 415


def test_upload_rejects_disguised_file(client) -> None:
    pid, h = new_project(client)
    r = upload(client, pid, h, b"<svg xmlns='http://www.w3.org/2000/svg'/>", ctype="image/png")
    assert r.status_code == 415 and r.json()["error"]["code"] == "UNSUPPORTED_TYPE"


def test_upload_rejects_corrupt_image(client) -> None:
    pid, h = new_project(client)
    r = upload(client, pid, h, b"\x89PNG\r\n\x1a\n" + b"\x00" * 100)
    assert r.status_code == 400 and r.json()["error"]["code"] == "IMAGE_UNREADABLE"


def test_upload_size_limit_streaming_and_declared(tmp_path) -> None:
    with client_for(make_settings(tmp_path, max_upload_bytes=10_000)) as c:
        pid, h = new_project(c)
        big = png_bytes(600, 600, (10, 20, 30), fmt="BMP")  # > 10 KB, any bytes
        r = upload(c, pid, h, big)
        assert r.status_code == 413 and r.json()["error"]["code"] == "UPLOAD_TOO_LARGE"

        def gen():
            for _ in range(20):
                yield b"\x00" * 1000

        r = c.put(f"/api/projects/{pid}/image", content=gen(), headers={**h, "Content-Type": "image/png"})
        assert r.status_code == 413


def test_upload_pixel_limit(tmp_path) -> None:
    with client_for(make_settings(tmp_path, max_image_pixels=100_000)) as c:
        pid, h = new_project(c)
        r = upload(c, pid, h, png_bytes(400, 400))
        assert r.status_code == 413 and r.json()["error"]["code"] == "IMAGE_TOO_LARGE"


def test_upload_normalises_jpeg_alpha_and_size(tmp_path) -> None:
    with client_for(make_settings(tmp_path, max_image_edge=500)) as c:
        pid, h = new_project(c)
        r = upload(c, pid, h, png_bytes(1000, 400, (0, 0, 0, 0), mode="RGBA"))
        assert r.status_code == 200
        assert (r.json()["width"], r.json()["height"]) == (500, 200)
        img = Image.open(io.BytesIO(c.get(f"/api/projects/{pid}/image", headers=h).content))
        assert img.mode == "RGB" and img.getpixel((10, 10)) == (255, 255, 255)  # alpha → white
        r = upload(c, pid, h, png_bytes(300, 200, (200, 0, 0), fmt="JPEG"), ctype="image/jpeg")
        assert r.status_code == 200 and r.json()["width"] == 300


def test_replacing_image_removes_old_file_and_observations(client, settings) -> None:
    pid, h = new_project(client)
    first = upload(client, pid, h).json()
    client.post(f"/api/projects/{pid}/extract", headers=h)
    second = upload(client, pid, h, png_bytes()).json()
    folder = settings.data_dir / "images" / pid
    assert sorted(p.name for p in folder.iterdir()) == [f"{second['id']}.png"]
    assert first["id"] != second["id"]
    assert client.get(f"/api/projects/{pid}", headers=h).json()["hasExtraction"] is False


def test_delete_removes_rows_files_and_cache(client, settings) -> None:
    pid, h = new_project(client)
    upload(client, pid, h)
    client.post(f"/api/projects/{pid}/extract", headers=h)
    folder = settings.data_dir / "images" / pid
    assert folder.exists()
    assert client.delete(f"/api/projects/{pid}", headers=h).status_code == 204
    assert not folder.exists()
    assert client.get(f"/api/projects/{pid}", headers=h).status_code == 404
    db = Database(settings.db_path)
    with db.conn() as c:
        assert c.execute("SELECT COUNT(*) FROM extraction_cache").fetchone()[0] == 0


def test_errors_are_safe_json(client) -> None:
    r = client.get("/api/nope")
    assert r.status_code == 404
    body = r.json()["error"]
    assert body["code"] == "NOT_FOUND" and body["requestId"]
