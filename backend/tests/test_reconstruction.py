"""Photo/video → 3D reconstruction jobs, floor plan → 3D model, cross-check, assets (no network)."""

from __future__ import annotations

import base64
import io
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from apiutil import client_for, make_settings, new_project, png_bytes, save_calibrated_sample, upload
from conftest import FIXTURES
from PIL import Image

from app.plan import schema as s
from app.reconstruction.astra import OpenAIAstraReconstructionProvider
from app.reconstruction.base import (
    Frame,
    ProviderOutput,
    ReconstructionOutput,
    ReconstructionRequest,
    RoomGeometry,
    output_json_schema,
)
from app.reconstruction.blender import ScriptRejected, run_blender, screen_script
from app.reconstruction.blender_script import plan_to_blender_script
from app.reconstruction.crosscheck import cross_check, glb_extents
from app.reconstruction.mock import MockReconstructionProvider
from app.reconstruction.to_plan import geometry_to_plan
from app.vision.base import ProviderError

BOX_GLB = (FIXTURES / "box.glb").read_bytes()
HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def photo(seed: int) -> bytes:
    return png_bytes(640, 480, (40 * seed % 255, 120, 200), fmt="JPEG")


def files(*blobs: bytes, ctype: str = "image/jpeg") -> list:
    return [("files", (f"f{i}.jpg", b, ctype)) for i, b in enumerate(blobs)]


def wait_job(client, pid: str, h: dict, job_id: str, timeout: float = 15.0) -> dict:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        job = client.get(f"/api/projects/{pid}/jobs/{job_id}", headers=h).json()
        if job["status"] in ("succeeded", "failed"):
            return job
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} did not finish: {job}")


class ScriptedProvider:
    """Returns scripted outputs (or raises), counting calls."""

    name = "mock"
    model = "scripted"

    def __init__(self, *outputs):
        self.outputs = list(outputs)
        self.requests: list[ReconstructionRequest] = []

    async def reconstruct(self, req, *, timeout_s):
        self.requests.append(req)
        item = self.outputs.pop(0)
        if isinstance(item, BaseException):
            raise item
        return ProviderOutput(data=item, usage={"input_tokens": 1000, "output_tokens": 2000})


def fake_blender(tmp_path: Path) -> Path:
    """A stand-in 'blender' that copies box.glb (or fails / hangs on markers in the script)."""
    path = tmp_path / "fake-blender"
    # Beside the binary: the macOS sandbox profile denies reads of the repository.
    (tmp_path / "box.glb").write_bytes(BOX_GLB)
    path.write_text(
        f"""#!{sys.executable}
import sys, shutil, time
args = sys.argv[sys.argv.index("--") + 1:]
script, glb, blend = args[:3]
src = open(script, encoding="utf-8").read()
if "HB_FAIL" in src:
    sys.exit(3)
if "HB_HANG" in src:
    time.sleep(30)
shutil.copy({str(tmp_path / "box.glb")!r}, glb)
open(blend, "wb").write(b"BLENDER-v402")
"""
    )
    path.chmod(0o755)
    return path


@pytest.fixture
def client(tmp_path):
    with client_for(make_settings(tmp_path)) as c:
        yield c


# --- photos -------------------------------------------------------------------------


def test_photos_job_produces_editable_plan_assets_and_confidence(client) -> None:
    pid, h = new_project(client)
    r = client.post(
        f"/api/projects/{pid}/reconstructions",
        headers=h,
        files=files(photo(1), photo(2), photo(3)),
        data={"roomName": "臥室", "notes": "門高約 210 公分"},
    )
    assert r.status_code == 202, r.text
    job = r.json()
    assert job["status"] in ("queued", "running", "succeeded") and job["kind"] == "photos_3d"
    assert job["frameCount"] == 3 and job["statusUrl"] == f"/api/projects/{pid}/jobs/{job['id']}"
    job = wait_job(client, pid, h, job["id"])
    assert job["status"] == "succeeded", job
    res = job["result"]
    plan = s.PlanV1.model_validate(res["plan"])
    assert plan.scan and plan.scan.format == "photos" and plan.scan.approximate
    assert len(plan.walls) == 4 and len(plan.openings) == 2
    assert [r.name for r in plan.rooms] == ["臥室"]
    assert all(w.confidence is not None and w.confidence <= 0.6 for w in plan.walls)
    assert plan.defaults.wall_height == 2700
    xs = [p.x for p in plan.rooms[0].polygon]
    assert max(xs) - min(xs) == 3880
    info = plan.reconstruction
    assert info and info.confidence == 0.62 and info.estimated_error_mm == 150 and info.frame_count == 3
    assert info.blender == "stored" and info.scale_reference
    codes = [w["code"] for w in res["warnings"]]
    assert (
        codes[:2] == ["RECONSTRUCTION_APPROXIMATE", "DEMO_RESULT"] and "WALL_THICKNESS_ASSUMED" not in codes
    )
    assert [i["code"] for i in res["issues"]] == ["NEEDS_CALIBRATION"] and res["confidence"] == 0.62
    kinds = sorted(a["kind"] for a in res["assets"])
    assert kinds == ["blender_script", "geometry_json", "glb"]
    assert {a.id for a in info.assets} == {a["id"] for a in res["assets"]}
    door = next(o for o in plan.openings if o.type == "door")
    assert "swing" in door.assumed and door.height == 2100

    glb = next(a for a in res["assets"] if a["kind"] == "glb")
    got = client.get(glb["url"], headers=h)
    assert got.status_code == 200 and got.content == BOX_GLB
    assert got.headers["content-type"] == "model/gltf-binary" and "no-store" in got.headers["cache-control"]
    assert client.get(glb["url"]).status_code == 401
    assert client.get(f"/api/projects/{pid}/assets/ast_nope", headers=h).status_code == 404
    py = next(a for a in res["assets"] if a["kind"] == "blender_script")
    assert "attachment" in client.get(py["url"], headers=h).headers["content-disposition"]

    # the draft saves through the normal optimistic PUT
    r = client.put(f"/api/projects/{pid}", headers=h, json={"version": 1, "plan": res["plan"]})
    assert r.status_code == 200, r.text
    assert [j["id"] for j in client.get(f"/api/projects/{pid}/jobs", headers=h).json()] == [job["id"]]


def test_reconstruction_upload_validation(tmp_path) -> None:
    with client_for(make_settings(tmp_path, recon_max_images=2)) as client:
        pid, h = new_project(client)
        url = f"/api/projects/{pid}/reconstructions"
        assert client.post(url, files=files(photo(1))).status_code == 401
        assert client.post(url, headers=h, content=b"x").status_code == 415
        r = client.post(url, headers=h, files=files(photo(1), photo(2), photo(3)))
        assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_UPLOAD"
        assert client.post(url, headers=h, data={"roomName": "x"}, files=[]).status_code in (400, 415)
        r = client.post(url, headers=h, files=files(b"not an image"))
        assert r.status_code == 415
        r = client.post(url, headers=h, files=files(photo(1)), data={"roomName": "x" * 41})
        assert r.status_code == 422
        r = client.post(url, headers=h, files=files(photo(1), ctype="application/pdf"))
        assert r.status_code == 415


def test_reconstruction_kill_switch_and_quota(tmp_path) -> None:
    with client_for(make_settings(tmp_path, reconstruction_enabled=False)) as client:
        pid, h = new_project(client)
        r = client.post(f"/api/projects/{pid}/reconstructions", headers=h, files=files(photo(1)))
        assert r.status_code == 503 and r.json()["error"]["code"] == "RECONSTRUCTION_DISABLED"
    with client_for(make_settings(tmp_path / "b", project_reconstruction_limit=1)) as client:
        pid, h = new_project(client)
        url = f"/api/projects/{pid}/reconstructions"
        assert client.post(url, headers=h, files=files(photo(1))).status_code == 202
        r = client.post(url, headers=h, files=files(photo(1)))
        assert r.status_code == 429 and r.json()["error"]["code"] == "PROJECT_QUOTA"


def test_idempotency_key_returns_the_same_job(client) -> None:
    pid, h = new_project(client)
    hdr = {**h, "Idempotency-Key": "recon-abc-0001"}
    a = client.post(f"/api/projects/{pid}/reconstructions", headers=hdr, files=files(photo(1))).json()
    b = client.post(f"/api/projects/{pid}/reconstructions", headers=hdr, files=files(photo(1))).json()
    assert a["id"] == b["id"]
    assert client.app.state.reconstruction_provider.calls <= 1
    wait_job(client, pid, h, a["id"])
    assert client.app.state.reconstruction_provider.calls == 1


# --- video ----------------------------------------------------------------------------


def make_video(tmp_path: Path, seconds: float) -> bytes:
    out = tmp_path / "clip.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
         f"testsrc=duration={seconds}:size=320x240:rate=10", "-pix_fmt", "yuv420p", str(out)],
        check=True, timeout=60,
    )  # fmt: skip
    return out.read_bytes()


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe not installed")
def test_video_job_extracts_keyframes(tmp_path) -> None:
    provider = MockReconstructionProvider(FIXTURES)
    seen = []
    orig = provider.reconstruct

    async def spy(req, *, timeout_s):
        seen.append(req)
        return await orig(req, timeout_s=timeout_s)

    provider.reconstruct = spy  # type: ignore[method-assign]
    video = make_video(tmp_path, 2)
    with client_for(
        make_settings(tmp_path, recon_video_frames=6), reconstruction_provider=provider
    ) as client:
        assert client.get("/api/config").json()["reconstruction"]["videoSupported"] is True
        pid, h = new_project(client)
        r = client.post(
            f"/api/projects/{pid}/reconstructions",
            headers=h,
            files=[("files", ("clip.mp4", video, "video/mp4"))],
        )
        assert r.status_code == 202, r.text
        assert r.json()["kind"] == "video_3d" and r.json()["frameCount"] == 6
        job = wait_job(client, pid, h, r.json()["id"])
        assert job["status"] == "succeeded"
        assert job["result"]["plan"]["scan"]["format"] == "video"
        assert job["result"]["plan"]["reconstruction"]["input"] == "video"
    req = seen[0]
    assert req.mode == "video" and len(req.frames) == 6
    assert all(f.media_type == "image/jpeg" and f.width == 320 for f in req.frames)


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe not installed")
def test_video_limits(tmp_path) -> None:
    video = make_video(tmp_path, 2)
    with client_for(make_settings(tmp_path, recon_max_video_seconds=1)) as client:
        pid, h = new_project(client)
        url = f"/api/projects/{pid}/reconstructions"
        r = client.post(url, headers=h, files=[("files", ("clip.mp4", video, "video/mp4"))])
        assert r.status_code == 413 and r.json()["error"]["code"] == "VIDEO_TOO_LONG"
        mixed = [("files", ("clip.mp4", video, "video/mp4")), *files(photo(1))]
        assert client.post(url, headers=h, files=mixed).status_code == 400
        r = client.post(
            url, headers=h, files=[("files", ("x.mp4", b"\0\0\0\x18ftypmp42garbage", "video/mp4"))]
        )
        assert r.status_code == 422 and r.json()["error"]["code"] == "VIDEO_UNREADABLE"
    with client_for(make_settings(tmp_path / "b", recon_max_upload_bytes=1000)) as client:
        pid, h = new_project(client)
        r = client.post(
            f"/api/projects/{pid}/reconstructions",
            headers=h,
            files=[("files", ("c.mp4", video, "video/mp4"))],
        )
        assert r.status_code == 413


def test_video_without_ffmpeg_is_rejected_clearly(tmp_path) -> None:
    with client_for(make_settings(tmp_path, ffmpeg_bin="/nonexistent/ffmpeg")) as client:
        assert client.get("/api/config").json()["reconstruction"]["videoSupported"] is False
        pid, h = new_project(client)
        r = client.post(
            f"/api/projects/{pid}/reconstructions",
            headers=h,
            files=[("files", ("c.mp4", b"\0\0\0\x18ftypmp42" + b"\0" * 64, "video/mp4"))],
        )
        assert r.status_code == 415 and r.json()["error"]["code"] == "VIDEO_UNSUPPORTED"


# --- failures and metering -------------------------------------------------------------


def test_failed_and_invalid_jobs_refund_credits(tmp_path) -> None:
    provider = ScriptedProvider(
        ProviderError("PROVIDER_UNAVAILABLE", "服務暫時無法使用"),
        {"geometry": {"walls": "nope"}},
        {
            "geometry": {
                "overallConfidence": 0.1,
                "rooms": [{"name": "客廳", "widthMm": 5000, "depthMm": 4000}],
            }
        },
    )
    settings = make_settings(tmp_path, billing_enabled=True, signup_credits=500)
    with client_for(settings, reconstruction_provider=provider) as client:
        acct = client.post("/api/accounts").json()
        ah = {"X-Account-Token": acct["accountToken"]}
        pid, h = new_project(client)
        url = f"/api/projects/{pid}/reconstructions"
        assert client.post(url, headers=h, files=files(photo(1))).status_code == 401
        job = client.post(url, headers={**h, **ah}, files=files(photo(1))).json()
        assert job["charge"]["credits"] == 150 and job["charge"]["status"] == "held"
        assert job["charge"]["balance"] == 520 - 150
        h = {**h, **ah}
        job = wait_job(client, pid, h, job["id"])
        assert job["status"] == "failed" and job["error"]["code"] == "PROVIDER_UNAVAILABLE"
        assert job["charge"]["status"] == "refunded" and job["charge"]["balance"] == 520

        job = wait_job(
            client, pid, h, client.post(url, headers={**h, **ah}, files=files(photo(1))).json()["id"]
        )
        assert job["error"]["code"] == "RECONSTRUCTION_INVALID" and job["charge"]["status"] == "refunded"

        # rooms-only geometry → rectangle, low confidence warning, charge committed
        job = wait_job(
            client, pid, h, client.post(url, headers={**h, **ah}, files=files(photo(1))).json()["id"]
        )
        assert job["status"] == "succeeded" and job["charge"]["status"] == "committed"
        assert job["charge"]["balance"] == 370
        assert job["result"]["usage"] == {"inputTokens": 1000, "outputTokens": 2000}
        codes = [w["code"] for w in job["result"]["warnings"]]
        assert "LOW_CONFIDENCE" in codes and "RECONSTRUCTION_NOTE" in codes
        room = job["result"]["plan"]["rooms"][0]
        xs = [p["x"] for p in room["polygon"]]
        assert room["name"] == "未命名空間" or room["name"] == "客廳"
        assert max(xs) - min(xs) == 5000
        assert client.app.state.meter.store.audit(acct["id"])


def test_per_plan_job_concurrency(tmp_path) -> None:
    provider = MockReconstructionProvider(FIXTURES, delay_ms=400)
    settings = make_settings(tmp_path, billing_enabled=True, signup_credits=1000)
    with client_for(settings, reconstruction_provider=provider) as client:
        ah = {"X-Account-Token": client.post("/api/accounts").json()["accountToken"]}
        pid, h = new_project(client)
        url = f"/api/projects/{pid}/reconstructions"
        first = client.post(url, headers={**h, **ah}, files=files(photo(1)))
        assert first.status_code == 202
        r = client.post(url, headers={**h, **ah}, files=files(photo(1)))
        assert r.status_code == 429 and r.json()["error"]["code"] == "TOO_MANY_JOBS"
        wait_job(client, pid, h, first.json()["id"])


def test_interrupted_jobs_are_failed_and_refunded_on_startup(tmp_path) -> None:
    settings = make_settings(tmp_path, billing_enabled=True, signup_credits=500)
    with client_for(settings) as client:
        acct = client.post("/api/accounts").json()
        pid, _ = new_project(client)
        meter = client.app.state.meter
        account = meter.store.get_account(acct["id"])
        res = meter.reserve(account, "astra_model", idempotency_key=None, ref=pid)
        client.app.state.db.create_job(
            {"id": "job_stale0001", "project_id": pid, "kind": "floorplan_3d", "status": "running",
             "reservation_id": res.id, "created_at": "2026-01-01", "updated_at": "2026-01-01"}
        )  # fmt: skip
        assert meter.store.balance(acct["id"]) == 520 - 150
    with client_for(settings) as client:
        row = client.app.state.db.get_job(pid, "job_stale0001")
        assert row["status"] == "failed" and row["error_code"] == "INTERRUPTED"
        assert client.app.state.meter.store.get_reservation(res.id)["status"] == "refunded"
        assert client.app.state.meter.store.balance(acct["id"]) == 520


def test_delete_project_removes_jobs_and_assets(client) -> None:
    pid, h = new_project(client)
    job = client.post(f"/api/projects/{pid}/reconstructions", headers=h, files=files(photo(1))).json()
    job = wait_job(client, pid, h, job["id"])
    asset = job["result"]["assets"][0]
    assert client.delete(f"/api/projects/{pid}", headers=h).status_code == 204
    db = client.app.state.db
    assert db.get_job(pid, job["id"]) is None and db.get_asset(pid, asset["id"]) is None


# --- floor plan → 3D model + cross-check ----------------------------------------------------


def saved_sample(client) -> tuple[str, dict, dict]:
    pid, h = new_project(client)
    upload(client, pid, h)
    return pid, h, save_calibrated_sample(client, pid, h)


def test_model3d_mock_matches_plan_and_recheck_detects_later_edits(client) -> None:
    pid, h, plan = saved_sample(client)
    r = client.post(f"/api/projects/{pid}/model3d", headers=h, json={})
    assert r.status_code == 202, r.text
    assert r.json()["kind"] == "floorplan_3d" and r.json()["planVersion"] == 2
    job = wait_job(client, pid, h, r.json()["id"])
    assert job["status"] == "succeeded", job
    res = job["result"]
    cc = res["crossCheck"]
    assert cc["ok"] is True and cc["compared"] >= 3 + 2 * len(plan["rooms"]) and cc["planVersion"] == 2
    assert res["blender"] == "stored" and "plan" not in res
    assert res["warnings"][0]["code"] == "DEMO_RESULT"
    script = next(a for a in res["assets"] if a["kind"] == "blender_script")
    text = client.get(script["url"], headers=h).text
    screen_script(text)  # the generated script passes our own static screen
    compile(text, "gen.py", "exec")

    # shrink the plan: the saved plan changes, the model does not → mismatches on recheck
    smaller = json.loads(json.dumps(plan))
    for w in smaller["walls"]:
        for p in (w["a"], w["b"]):
            if p["x"] == max(max(ww["a"]["x"], ww["b"]["x"]) for ww in plan["walls"]):
                p["x"] -= 600
    smaller.pop("rooms")
    smaller["openings"] = []
    r = client.put(f"/api/projects/{pid}", headers=h, json={"version": 2, "plan": smaller})
    assert r.status_code == 200, r.text
    cc = client.post(f"/api/projects/{pid}/jobs/{job['id']}/crosscheck", headers=h).json()
    assert cc["ok"] is False and cc["planVersion"] == 3
    m = next(m for m in cc["mismatches"] if m["subject"] == "overall" and m["dimension"] == "width")
    assert m["diffMm"] == 600 and m["source"] == "geometry"
    assert cc["unmatchedRooms"] and cc["warnings"][0]["code"] == "MODEL_DIMENSION_MISMATCH"
    assert "以平面為準" in cc["warnings"][0]["message"]


def test_model3d_reports_mismatches_beyond_tolerance(tmp_path) -> None:
    out = {
        "geometry": {
            "overallConfidence": 0.8,
            "boundingBox": {"widthMm": 9800, "depthMm": 9300, "heightMm": 3000},
            "rooms": [
                {"name": "主臥室", "widthMm": 3440, "depthMm": 4100},
                {"name": "倉庫", "widthMm": 1000},
            ],
        },
        "blenderScript": "import bpy\n",
    }
    provider = ScriptedProvider(out)
    with client_for(make_settings(tmp_path), reconstruction_provider=provider) as client:
        pid, h, _plan = saved_sample(client)
        job = client.post(f"/api/projects/{pid}/model3d", headers=h).json()
        job = wait_job(client, pid, h, job["id"])
        cc = job["result"]["crossCheck"]
        subjects = {(m["subject"], m["dimension"]) for m in cc["mismatches"]}
        # overall depth 9300 vs 8600: +700 > 5 % (430); width 9800 vs 9800 matches
        assert ("overall", "depth") in subjects and ("overall", "width") not in subjects
        assert ("room:主臥室", "width") in subjects  # 4100 vs 3440
        assert cc["unmatchedRooms"] == ["倉庫"]
        assert len(job["result"]["warnings"]) == len(cc["mismatches"])
    req = provider.requests[0]
    assert req.mode == "floorplan" and len(req.frames) == 1 and req.frames[0].media_type == "image/png"
    assert req.plan and req.plan["walls"] and "extraction" in req.plan


def test_model3d_with_unsaved_draft_and_without_image(client) -> None:
    pid, h = new_project(client)
    r = client.post(f"/api/projects/{pid}/model3d", headers=h, json={"useImage": False})
    assert r.status_code == 409 and r.json()["error"]["code"] == "PLAN_EMPTY"
    upload(client, pid, h)
    draft = save_calibrated_sample(client, pid, h)
    r = client.post(f"/api/projects/{pid}/model3d", headers=h, json={"plan": draft, "useImage": False})
    assert r.status_code == 202 and "planVersion" not in r.json()
    job = wait_job(client, pid, h, r.json()["id"])
    assert job["result"]["crossCheck"]["ok"] is True and "planVersion" not in job["result"]["crossCheck"]
    wrong = {**draft, "id": "someoneelse"}
    assert client.post(f"/api/projects/{pid}/model3d", headers=h, json={"plan": wrong}).status_code == 422
    # recheck needs a saved plan with walls
    empty = {k: draft[k] for k in ("id", "name", "meta")}
    assert (
        client.put(f"/api/projects/{pid}", headers=h, json={"version": 2, "plan": empty}).status_code == 200
    )
    r = client.post(f"/api/projects/{pid}/jobs/{job['id']}/crosscheck", headers=h)
    assert r.status_code == 409


def test_blender_execution_produces_glb_and_blend_and_glb_is_cross_checked(tmp_path) -> None:
    settings = make_settings(tmp_path, blender_bin=fake_blender(tmp_path))
    with client_for(settings) as client:
        assert client.get("/api/config").json()["reconstruction"]["blenderEnabled"] is True
        pid, h, _plan = saved_sample(client)
        job = wait_job(client, pid, h, client.post(f"/api/projects/{pid}/model3d", headers=h).json()["id"])
        res = job["result"]
        assert res["blender"] == "executed", job
        assert sorted(a["kind"] for a in res["assets"]) == ["blend", "blender_script", "geometry_json", "glb"]
        glb = next(a for a in res["assets"] if a["kind"] == "glb")
        assert client.get(glb["url"], headers=h).content == BOX_GLB
        # box.glb is 4.0 x 3.0 x 2.7 m — far from the 9.8 x 8.6 m sample → GLB mismatches
        glb_mm = [m for m in res["crossCheck"]["mismatches"] if m["source"] == "glb"]
        assert {m["dimension"] for m in glb_mm} == {"width", "depth", "height"}
        # photo jobs: the executed GLB wins and the plan records it
        job = client.post(f"/api/projects/{pid}/reconstructions", headers=h, files=files(photo(1))).json()
        job = wait_job(client, pid, h, job["id"])
        assert job["result"]["plan"]["reconstruction"]["blender"] == "executed"
        assert sum(a["kind"] == "glb" for a in job["result"]["assets"]) == 2


# --- unit: blender runner, crosscheck, to_plan, providers ----------------------------------------


@pytest.mark.parametrize(
    "src",
    [
        "import os\n",
        "import bpy, subprocess\nfrom subprocess import run\n",
        "from urllib import request\n",
        "x = open('/etc/passwd')\n",
        "__import__('socket')\n",
        "bpy.ops.wm.save_as_mainfile(filepath='/tmp/x')\n",
        "getattr(bpy, 'ops')\n",
    ],
)
def test_script_screen_rejects_dangerous_constructs(src) -> None:
    with pytest.raises(ScriptRejected):
        screen_script(src)


def test_run_blender_failures_are_contained(tmp_path) -> None:
    bin_ = fake_blender(tmp_path)
    ok = run_blender(bin_, "import bpy\n", timeout_s=20, max_output_bytes=10_000_000)
    assert ok.ok and ok.glb == BOX_GLB and ok.blend == b"BLENDER-v402"
    assert run_blender(bin_, "import os\n", timeout_s=20, max_output_bytes=10**7).error == "script_rejected"
    assert run_blender(bin_, "# HB_FAIL\n", timeout_s=20, max_output_bytes=10**7).error == "exit_3"
    t0 = time.monotonic()
    assert run_blender(bin_, "# HB_HANG\n", timeout_s=1, max_output_bytes=10**7).error == "timeout"
    assert time.monotonic() - t0 < 10
    # output larger than the cap is refused
    assert not run_blender(bin_, "import bpy\n", timeout_s=20, max_output_bytes=100).ok


def test_blender_env_has_no_secrets(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-should-not-leak")
    # The probe reports its environment through the sandbox's only writable place, the
    # per-run work dir: it writes it as the "GLB" output (argv after "--": script, glb,
    # blend), which run_blender returns. Writing anywhere else is blocked by the macOS /
    # Linux sandboxes, so res.ok also proves the probe really ran inside them.
    probe = tmp_path / "probe-blender"
    probe.write_text(
        f"#!{sys.executable}\nimport os, json, sys\n"
        "glb = sys.argv[sys.argv.index('--') + 2]\n"
        "open(glb, 'wb').write(b'glTF' + json.dumps(dict(os.environ)).encode())\n"
    )
    probe.chmod(0o755)
    res = run_blender(probe, "import bpy\n", timeout_s=20, max_output_bytes=10**7, deny_network=False)
    assert res.ok, res.error
    env = json.loads(res.glb[4:])
    assert "PATH" in env  # it is the child's real environment
    assert "OPENAI_API_KEY" not in env and not any(k.endswith("_API_KEY") for k in env)
    assert not any("sk-should-not-leak" in v for v in env.values())


def test_glb_extents_and_unreadable_glb() -> None:
    assert glb_extents(BOX_GLB) == (4000, 3000, 2700)
    assert glb_extents(b"glTFgarbage") is None


def test_crosscheck_is_rotation_agnostic_and_respects_tolerance() -> None:
    plan = s.PlanV1.model_validate_json((FIXTURES / "sample_2r2l.expected.json").read_text())
    w, d = 9800, 8600  # sample outer extents incl. 200 mm exterior walls
    geo = RoomGeometry.model_validate(
        {"overallConfidence": 1, "boundingBox": {"widthMm": d, "depthMm": w + 140, "heightMm": 3000}}
    )
    cc = cross_check(plan, geo, None, tolerance_pct=5, tolerance_mm=150, plan_version=1)
    assert cc.ok and cc.compared == 3
    cc = cross_check(plan, geo, None, tolerance_pct=0, tolerance_mm=100, plan_version=1)
    assert not cc.ok and cc.mismatches[0].diff_mm == 140


def test_crosscheck_matches_duplicate_room_names_one_to_one() -> None:
    # Real plans repeat names (室, 陽台). Each model room must be compared with its
    # own plan room, not with whichever plan room of that name comes last.
    plan = s.PlanV1.model_validate_json((FIXTURES / "sample_2r2l.expected.json").read_text())
    rooms = [r for r in plan.rooms if r.label_at is not None][:2]
    assert len(rooms) == 2
    a, b = rooms
    a.name = b.name = "室"
    plan.rooms = [a, b]

    def ext(r):
        xs = [p.x for p in r.polygon]
        ys = [p.y for p in r.polygon]
        return max(xs) - min(xs), max(ys) - min(ys)

    geo = RoomGeometry.model_validate(
        {
            "overallConfidence": 1,
            "rooms": [
                {
                    "name": "室",
                    "labelAt": {"x": b.label_at.x, "y": b.label_at.y},
                    "widthMm": ext(b)[0],
                    "depthMm": ext(b)[1],
                },
                {
                    "name": "室",
                    "labelAt": {"x": a.label_at.x, "y": a.label_at.y},
                    "widthMm": ext(a)[0],
                    "depthMm": ext(a)[1],
                },
                {"name": "陽台", "widthMm": 1000, "depthMm": 1000},
            ],
        }
    )
    cc = cross_check(plan, geo, None, tolerance_pct=0, tolerance_mm=0, plan_version=1)
    assert cc.compared == 4 and cc.mismatches == [] and cc.unmatched_rooms == ["陽台"]

    # without label anchors, duplicates pair in plan order and a real error is still reported
    geo2 = RoomGeometry.model_validate(
        {
            "overallConfidence": 1,
            "rooms": [
                {"name": "室", "widthMm": ext(a)[0], "depthMm": ext(a)[1]},
                {"name": "室", "widthMm": ext(b)[0] + 900, "depthMm": ext(b)[1]},
            ],
        }
    )
    cc = cross_check(plan, geo2, None, tolerance_pct=5, tolerance_mm=150, plan_version=1)
    assert len(cc.mismatches) == 1 and cc.mismatches[0].diff_mm == 900


def test_to_plan_rejects_empty_geometry_and_keeps_unplaced_openings() -> None:
    current = s.empty_plan("p1", "x", "2026-01-01")
    info = s.ReconstructionInfo(
        job_id="j1", input="photos", provider="mock", model="m", at="t", frame_count=1, confidence=0.5,
        blender="none",
    )  # fmt: skip
    with pytest.raises(ValueError):
        geometry_to_plan(RoomGeometry(overall_confidence=0.5), current, "t", info)
    geo = RoomGeometry.model_validate(
        json.loads((FIXTURES / "reconstruction" / "mock_room.geometry.json").read_text())
    )
    geo.openings[0].a.y = 900  # 900 mm off the wall: cannot be hosted
    geo.openings[0].b.y = 900
    plan = geometry_to_plan(geo, current, "t", info)
    assert len(plan.openings) == 1 and plan.scan and len(plan.scan.unplaced_openings) == 1
    assert "OPENING_UNATTACHED" in [w.code for w in plan.scan.warnings]


def test_plan_to_blender_script_cuts_openings() -> None:
    plan = json.loads((FIXTURES / "sample_2r2l.expected.json").read_text())
    script = plan_to_blender_script(plan)
    screen_script(script)
    body = script.split("SEGMENTS = ")[1].split("\nFLOORS")[0]
    segments = eval(body)
    names = [seg[0] for seg in segments]
    assert sum(n.startswith(("Door_", "Window_")) for n in names) == len(plan["openings"])
    assert all(seg[3] > 0 and seg[6] > seg[5] for seg in segments)


def test_astra_provider_request_and_response_parsing() -> None:
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers["authorization"]
        captured["body"] = json.loads(request.content)
        out = {"geometry": {"overallConfidence": 0.7}, "blenderScript": "import bpy\n"}
        return httpx.Response(
            200,
            json={
                "output": [
                    {"type": "reasoning", "summary": []},
                    {"type": "message", "content": [{"type": "output_text", "text": json.dumps(out)}]},
                ],
                "usage": {"input_tokens": 12345, "output_tokens": 6789},
            },
        )

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            p = OpenAIAstraReconstructionProvider(
                c, "sk-test", "gpt-6.3-astra", "https://api.openai.com", 64000
            )
            img = Image.new("RGB", (8, 8))
            buf = io.BytesIO()
            img.save(buf, "JPEG")
            frame = Frame(buf.getvalue(), "image/jpeg", 8, 8, "0" * 64)
            return await p.reconstruct(
                ReconstructionRequest("photos", [frame, frame], room_name="臥室"), timeout_s=5
            )

    import asyncio

    out = asyncio.run(go())
    assert out.usage == {"input_tokens": 12345, "output_tokens": 6789}
    assert ReconstructionOutput.model_validate(out.data).geometry.overall_confidence == 0.7
    body = captured["body"]
    assert captured["url"] == "https://api.openai.com/v1/responses" and captured["auth"] == "Bearer sk-test"
    assert body["model"] == "gpt-6.3-astra" and body["text"]["format"]["type"] == "json_schema"
    images = [c for c in body["input"][0]["content"] if c["type"] == "input_image"]
    assert len(images) == 2 and images[0]["image_url"].startswith("data:image/jpeg;base64,")
    assert "臥室" in body["input"][0]["content"][0]["text"]
    assert "$defs" not in json.dumps(output_json_schema())


@pytest.mark.parametrize(("status", "code"), [(429, "PROVIDER_RATE_LIMITED"), (500, "PROVIDER_UNAVAILABLE")])
def test_astra_provider_maps_errors(status, code) -> None:
    async def go():
        transport = httpx.MockTransport(lambda r: httpx.Response(status, text="upstream secret detail"))
        async with httpx.AsyncClient(transport=transport) as c:
            p = OpenAIAstraReconstructionProvider(c, "k", "m", "https://x", 10)
            await p.reconstruct(ReconstructionRequest("photos", []), timeout_s=5)

    import asyncio

    with pytest.raises(ProviderError) as e:
        asyncio.run(go())
    assert e.value.code == code and "secret" not in e.value.message


def test_registry_picks_astra_with_key_and_mock_without(tmp_path) -> None:
    from app.reconstruction.registry import get_reconstruction_provider

    async def go(**kw):
        async with httpx.AsyncClient() as c:
            return get_reconstruction_provider(make_settings(tmp_path, **kw), c)

    import asyncio

    assert asyncio.run(go()).name == "mock"
    p = asyncio.run(go(openai_api_key="sk-x"))
    assert p.name == "openai_astra" and p.model == "gpt-6.3-astra"
    assert asyncio.run(go(openai_api_key="sk-x", astra_model="gpt-x")).model == "gpt-x"
    assert asyncio.run(go(reconstruction_provider="openai_astra")).name == "openai_astra"  # unconfigured


def test_mock_glb_payload_is_valid_base64() -> None:
    import asyncio

    out = asyncio.run(
        MockReconstructionProvider(FIXTURES).reconstruct(ReconstructionRequest("photos", []), timeout_s=1)
    )
    assert base64.b64decode(out.data["glbBase64"]) == BOX_GLB
