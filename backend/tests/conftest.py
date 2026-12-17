from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
FIXTURES = BACKEND / "fixtures"
SAMPLE_PNG = FIXTURES / "sample_2r2l.png"
SAMPLE_RAW = FIXTURES / "sample_2r2l.raw.json"
SAMPLE_EXPECTED = FIXTURES / "sample_2r2l.expected.json"

sys.path.insert(0, str(BACKEND / "scripts"))


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never see real keys or provider settings from the environment."""
    for key in list(os.environ):
        upper = key.upper()
        if upper.endswith("_API_KEY") or upper.startswith(
            (
                "VISION_",
                "ANTHROPIC_",
                "OPENAI_",
                "GEMINI_",
                "MOCK_",
                "EXTRACTION_",
                "ACCESS_CODE",
                "HOMEBODY_",
                "APP_ENV",
                "BLENDER_",
                "PAYUNI_",
                "ECPAY_",
                "STRIPE_",
                "BILLING_",
                "LINUX_SANDBOX",
            )
        ):
            monkeypatch.delenv(key, raising=False)
    # create_app() configures the process-wide Linux sandbox policy; never leak it between tests.
    from app.security import linux_sandbox

    monkeypatch.setattr(linux_sandbox, "_state", {"mode": "auto", "production": False})


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def sample_raw_dict() -> dict:
    return json.loads(SAMPLE_RAW.read_text())


@pytest.fixture
def sample_expected() -> dict:
    return json.loads(SAMPLE_EXPECTED.read_text())
