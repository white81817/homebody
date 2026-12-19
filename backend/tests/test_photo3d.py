import asyncio
import json
import re
import time

import httpx
import numpy as np
import pytest
from conftest import SAMPLE_PNG
from fastapi.testclient import TestClient

from app.main import Settings, create_app
from app.photo3d.analyze import analyze_furniture_openai
from app.photo3d.fal_client import submit_and_poll
from app.photo3d.glb_norm import make_mock_glb, normalize_glb


def test_bounds():
    result = normalize_glb(make_mock_glb(0.9, 1, 0.7), 2, 3, 4)
    assert result.vertex_count > 0
    np.testing.assert_allclose(
        normalize_glb(result.glb_bytes, 1, 1, 1).original_bounds_m, [[-1, 0, -2], [1, 3, 2]], atol=1e-6
    )


def test_analysis():
    def respond(req):
        d = dict(
            found=True,
            name_zh="桌子",
            room_group="客廳",
            category="桌",
            width_mm=6000,
            depth_mm=10,
            height_mm=800,
            bbox=[-0.1, 0, 1, 1.2],
        )
        return httpx.Response(
            200, json={"output": [{"content": [{"type": "output_text", "text": json.dumps(d)}]}]}
        )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as c:
            a = await analyze_furniture_openai(
                c, Settings(_env_file=None, openai_api_key="test"), b"png", "image/png"
            )
            assert (a.width_mm, a.depth_mm, a.bbox) == (5000, 150, (0, 0, 1, 1))

    asyncio.run(run())


@pytest.mark.parametrize("status", ["COMPLETED", "FAILED", "CANCELLED"])
def test_queue(status):
    states = iter(["IN_QUEUE", "IN_PROGRESS", status])

    def respond(req):
        assert req.headers["authorization"] == "Key test"
        if req.method == "POST":
            return httpx.Response(200, json=dict(status_url="https://q/s", response_url="https://q/r"))
        return httpx.Response(200, json={"status": next(states)} if req.url.path == "/s" else {"done": True})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as c:
            return await submit_and_poll(c, "https://q", "test", "model", {}, poll_interval_s=0)

    if status == "COMPLETED":
        assert asyncio.run(run())["done"]
    else:
        with pytest.raises(RuntimeError):
            asyncio.run(run())


def test_flow(tmp_path):
    s = Settings(
        _env_file=None,
        data_dir=tmp_path,
        photo3d_provider="mock",
        daily_photo3d_limit=1,
        vision_provider="mock",
    )
    with TestClient(create_app(s)) as c:
        assert c.get("/api/photo3d/config").json()["enabled"]
        p = c.post("/api/projects").json()
        root = "/api/projects/" + p["id"]
        custom = root + "/custom-furniture"
        assert c.get(custom).status_code != 200
        c.headers["X-Edit-Token"] = p["editToken"]

        def prep(name):
            return c.post(
                root + "/photo3d/prepare", files={"file": (name, SAMPLE_PNG.read_bytes(), "image/png")}
            )

        assert prep("nofurniture.png").status_code == 422
        data = prep("chair.png").json()
        assert c.get(root + "/photo3d/preps/" + data["prepId"] + "/image").content.startswith(b"\x89PNG")
        body = {k: v for k, v in data["analysis"].items() if k not in ("found", "bbox", "notes")}
        body.update(prepId=data["prepId"], widthMm=1300)
        url = root + "/photo3d/generate"
        job = c.post(url, json=body)
        assert job.status_code == 202
        for _ in range(100):
            j = c.get(job.json()["statusUrl"]).json()
            if j["status"] in ("failed", "succeeded"):
                break
            time.sleep(0.03)
        assert j["status"] == "succeeded"
        key = j["result"]["customFurnitureId"]
        assert re.fullmatch("custom_[a-f0-9]{12}", key)
        assert c.get(custom).json()[0]["widthMm"] == 1300
        saved = c.get(root).json()
        plan = saved["plan"]
        plan["furniture"] = [
            dict(id="placed", catalogId=key, at=dict(x=0, y=0), rotation=0, size=dict(w=1300, h=900, d=820))
        ]
        other = c.post("/api/projects").json()
        assert (
            c.put(
                "/api/projects/" + other["id"],
                headers={"X-Edit-Token": other["editToken"]},
                json=dict(version=other["version"], plan=dict(plan, id=other["id"])),
            ).status_code
            == 422
        )
        assert c.put(root, json=dict(version=saved["version"], plan=plan)).status_code == 200
        path = custom + "/" + key
        assert c.get(path + "/model.glb").content.startswith(b"glTF")
        assert c.get(path + "/thumbnail.png").content.startswith(b"\x89PNG")
        assert c.delete(path).status_code == 204
        assert c.get(custom).json() == []
        assert c.post(url, json=body).status_code == 429
        s.photo3d_enabled = False
        assert prep("chair.png").status_code == 503


@pytest.mark.parametrize("model", ["fal-ai/trellis", "fal-ai/hunyuan3d-v3", "other"])
def test_fal_model_payload_and_limit(model):
    from app.photo3d.fal_client import generate_3d_fal

    def respond(req):
        if req.method == "POST":
            payload = json.loads(req.content)
            if "hunyuan" in model:
                assert payload["generate_type"] == "LowPoly"
                assert payload["input_image_url"].startswith("data:image/png;base64,")
            else:
                assert payload["image_url"].startswith("data:image/png;base64,")
                if "trellis" in model:
                    assert payload["mesh_simplify"] == 0.95 and payload["texture_size"] == 1024
            return httpx.Response(200, json=dict(status_url="https://q/s", response_url="https://q/r"))
        if req.url.path == "/s":
            return httpx.Response(200, json={"status": "COMPLETED"})
        if req.url.path == "/r":
            return httpx.Response(200, json={"model_urls": {"glb": {"url": "https://cdn/model"}}})
        assert "authorization" not in req.headers
        return httpx.Response(200, content=b"glTF")

    async def run():
        s = Settings(_env_file=None, fal_3d_model=model, fal_queue_base_url="https://q", fal_key="test")
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as c:
            assert await generate_3d_fal(c, s, b"png") == b"glTF"
            s.max_asset_bytes = 3
            with pytest.raises(ValueError, match="too large"):
                await generate_3d_fal(c, s, b"png")

    asyncio.run(run())


def test_scene_transforms():
    from app.photo3d.glb_norm import _pack

    raw = make_mock_glb(2, 3, 4)
    end = 20 + int.from_bytes(raw[12:16], "little")
    doc = json.loads(raw[20:end])
    doc["nodes"][0].update(translation=[1, 0, 0], scale=[2, 1, 1], rotation=[0, 0, 1, 0])
    doc["nodes"].append({"matrix": [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 2, 3, 4, 1], "children": [0]})
    doc["scenes"][0]["nodes"] = [1]
    result = normalize_glb(_pack(doc, raw[end + 8 :]), 1, 1, 1)
    np.testing.assert_allclose(result.original_bounds_m, [[1, 0, 2], [5, 3, 6]])
    with pytest.raises(ValueError):
        normalize_glb(raw[:-1], 1, 1, 1)
