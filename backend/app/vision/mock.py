"""Deterministic offline provider: looks up a recorded extraction by pixel SHA-256.

Unknown images fail explicitly (never return another plan's geometry) unless
``MOCK_FALLBACK_SAMPLE=1`` is set for local demos.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from ..images import PreparedImage
from .base import ProviderError

SAMPLE_RAW = "sample_2r2l.raw.json"


class MockProvider:
    name = "mock"
    model = "mock-1"

    def __init__(self, fixtures_dir: Path, *, delay_ms: int = 0, fallback_sample: bool = False):
        self.fixtures_dir = fixtures_dir
        self.delay_ms = delay_ms
        self.fallback_sample = fallback_sample

    def _index(self) -> dict[str, str]:
        path = self.fixtures_dir / "mock_index.json"
        return json.loads(path.read_text()) if path.exists() else {}

    async def extract(
        self, image: PreparedImage, *, timeout_s: float, repair_hint: str | None = None
    ) -> dict[str, Any]:
        if self.delay_ms:
            await asyncio.sleep(self.delay_ms / 1000)
        name = self._index().get(image.sha256)
        if name is None and self.fallback_sample:
            name = SAMPLE_RAW
        if name is None:
            raise ProviderError(
                "MOCK_UNKNOWN_IMAGE",
                "示範模式僅能辨識範例平面圖；請設定影像辨識服務金鑰後再試。",
                status=422,
            )
        path = (self.fixtures_dir / name).resolve()
        if path.parent != self.fixtures_dir.resolve():
            raise ProviderError("MOCK_UNKNOWN_IMAGE", "示範資料設定錯誤。", status=500)
        return json.loads(path.read_text())
