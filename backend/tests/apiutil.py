from __future__ import annotations

import asyncio
import io
from pathlib import Path
from typing import Any

from conftest import SAMPLE_PNG, SAMPLE_RAW
from fastapi.testclient import TestClient
from PIL import Image

from app.config import Settings
from app.main import create_app


def make_settings(tmp_path: Path, **kw: Any) -> Settings:
    base = dict(
        data_dir=tmp_path / "data",
        frontend_dist=tmp_path / "no-dist",
        vision_provider="mock",
    )
    base.update(kw)
    return Settings(_env_file=None, **base)


def client_for(settings: Settings, **kw: Any) -> TestClient:
    return TestClient(create_app(settings, **kw))


def new_project(client: TestClient, name: str = "測試") -> tuple[str, dict[str, str]]:
    r = client.post("/api/projects", json={"name": name})
    assert r.status_code == 201, r.text
    body = r.json()
    return body["id"], {"X-Edit-Token": body["editToken"]}


def upload(client: TestClient, pid: str, headers: dict, data: bytes | None = None, ctype: str = "image/png"):
    data = SAMPLE_PNG.read_bytes() if data is None else data
    return client.put(f"/api/projects/{pid}/image", content=data, headers={**headers, "Content-Type": ctype})


def png_bytes(
    w: int = 200, h: int = 150, color: tuple = (255, 255, 255), fmt: str = "PNG", mode: str = "RGB"
) -> bytes:
    img = Image.new(mode, (w, h), color)
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


class CountingProvider:
    """Fake provider: counts calls, returns the sample raw (or scripted responses)."""

    name = "mock"
    model = "counting"

    def __init__(self, responses: list[Any] | None = None, delay_s: float = 0.0):
        self.calls = 0
        self.hints: list[str | None] = []
        self.responses = responses
        self.delay_s = delay_s
        self.sample = __import__("json").loads(SAMPLE_RAW.read_text())

    async def extract(self, image, *, timeout_s, repair_hint=None):
        self.calls += 1
        self.hints.append(repair_hint)
        if self.delay_s:
            await asyncio.sleep(self.delay_s)
        if self.responses:
            item = self.responses.pop(0)
            if isinstance(item, BaseException):
                raise item
            return item
        return self.sample


def save_calibrated_sample(client, pid, h):
    calibration = {"a": {"x": 150, "y": 150}, "b": {"x": 510, "y": 150}, "lengthMm": 3600}
    plan = client.post(f"/api/projects/{pid}/extract", headers=h, json={"calibration": calibration}).json()[
        "plan"
    ]
    assert client.put(f"/api/projects/{pid}", headers=h, json={"version": 1, "plan": plan}).status_code == 200
    return plan
