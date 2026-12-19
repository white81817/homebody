"""Provider adapters: request shape + response parsing via httpx.MockTransport.
No network, no real keys."""

from __future__ import annotations

import base64
import json

import httpx
import pytest
from conftest import SAMPLE_PNG

from app.config import Settings
from app.images import normalize_image
from app.vision.base import TOOL_NAME, ProviderError, raw_json_schema
from app.vision.http_providers import AnthropicProvider, GeminiProvider, OpenAIProvider
from app.vision.mock import MockProvider
from app.vision.raw import RawExtraction
from app.vision.registry import UnconfiguredProvider, get_provider, resolve_provider_name

FAKE_KEY = "test-key-not-real"


@pytest.fixture(scope="module")
def image():
    return normalize_image(SAMPLE_PNG.read_bytes(), max_pixels=40_000_000, max_edge=2048)


@pytest.fixture
def raw(sample_raw_dict):
    return sample_raw_dict


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_schema_for_providers_has_no_refs() -> None:
    text = json.dumps(raw_json_schema())
    assert "$ref" not in text and "$defs" not in text
    assert raw_json_schema()["properties"]["walls"]["items"]["properties"]["thickness_px"]["type"] == "number"


@pytest.mark.anyio
async def test_anthropic_request_and_parse(image, raw) -> None:
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["url"] = str(req.url)
        seen["headers"] = req.headers
        seen["body"] = json.loads(req.content)
        return httpx.Response(
            200,
            json={
                "content": [
                    {"type": "text", "text": "ok"},
                    {"type": "tool_use", "name": TOOL_NAME, "id": "t1", "input": raw},
                ]
            },
        )

    async with _client(handler) as c:
        p = AnthropicProvider(c, FAKE_KEY, "claude-opus-5-5", "https://api.anthropic.com", 16000)
        out = await p.extract(image, timeout_s=30, repair_hint="walls[0]: bad")
    assert RawExtraction.model_validate(out).walls
    assert seen["url"] == "https://api.anthropic.com/v1/messages"
    assert seen["headers"]["x-api-key"] == FAKE_KEY
    assert seen["headers"]["anthropic-version"] == "2023-06-01"
    body = seen["body"]
    assert body["model"] == "claude-opus-5-5"
    assert body["tool_choice"] == {"type": "tool", "name": TOOL_NAME}
    assert body["tools"][0]["input_schema"]["type"] == "object"
    img_block, text_block = body["messages"][0]["content"]
    assert img_block["source"]["media_type"] == "image/png"
    assert base64.b64decode(img_block["source"]["data"]) == image.png
    assert "1260×1200" in text_block["text"] and "walls[0]: bad" in text_block["text"]
    assert "建商平面配置圖" in body["system"]


@pytest.mark.anyio
async def test_openai_request_and_parse(image, raw) -> None:
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["url"] = str(req.url)
        seen["auth"] = req.headers["authorization"]
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(raw)}}]})

    async with _client(handler) as c:
        p = OpenAIProvider(c, FAKE_KEY, "some-vision-model", "https://api.openai.com", 16000)
        out = await p.extract(image, timeout_s=30)
    assert out == raw
    assert seen["url"] == "https://api.openai.com/v1/chat/completions"
    assert seen["auth"] == f"Bearer {FAKE_KEY}"
    rf = seen["body"]["response_format"]
    assert rf["type"] == "json_schema" and rf["json_schema"]["name"] == TOOL_NAME
    url = seen["body"]["messages"][1]["content"][1]["image_url"]["url"]
    assert url.startswith("data:image/png;base64,")


@pytest.mark.anyio
async def test_gemini_request_and_parse(image, raw) -> None:
    seen = {}
    text = json.dumps(raw)

    def handler(req: httpx.Request) -> httpx.Response:
        seen["url"] = str(req.url)
        seen["key"] = req.headers["x-goog-api-key"]
        seen["body"] = json.loads(req.content)
        half = len(text) // 2
        return httpx.Response(
            200, json={"candidates": [{"content": {"parts": [{"text": text[:half]}, {"text": text[half:]}]}}]}
        )

    async with _client(handler) as c:
        p = GeminiProvider(
            c, FAKE_KEY, "some-gemini-model", "https://generativelanguage.googleapis.com", 16000
        )
        out = await p.extract(image, timeout_s=30)
    assert out == raw
    assert seen["url"].endswith("/v1beta/models/some-gemini-model:generateContent")
    assert seen["key"] == FAKE_KEY
    gc = seen["body"]["generationConfig"]
    assert gc["responseMimeType"] == "application/json" and "responseJsonSchema" in gc
    assert seen["body"]["contents"][0]["parts"][0]["inlineData"]["mimeType"] == "image/png"


@pytest.mark.anyio
@pytest.mark.parametrize(
    "status, code, http_status",
    [
        (429, "PROVIDER_RATE_LIMITED", 503),
        (401, "PROVIDER_AUTH", 503),
        (500, "PROVIDER_UNAVAILABLE", 502),
        (400, "PROVIDER_REJECTED", 502),
    ],
)
async def test_http_errors_mapped_without_echo(image, status, code, http_status) -> None:
    def handler(req):
        return httpx.Response(
            status, json={"error": {"message": "SECRET UPSTREAM DETAIL"}}, headers={"retry-after": "12"}
        )

    async with _client(handler) as c:
        for cls in (AnthropicProvider, OpenAIProvider, GeminiProvider):
            p = cls(c, FAKE_KEY, "m", "https://x.invalid", 100)
            with pytest.raises(ProviderError) as e:
                await p.extract(image, timeout_s=5)
            assert e.value.code == code and e.value.status == http_status
            assert "SECRET" not in e.value.message
            if status == 429:
                assert e.value.retry_after == 12


@pytest.mark.anyio
async def test_timeout_and_garbage_mapped(image) -> None:
    def slow(req):
        raise httpx.ReadTimeout("slow", request=req)

    async with _client(slow) as c:
        with pytest.raises(ProviderError) as e:
            await AnthropicProvider(c, FAKE_KEY, "m", "https://x.invalid", 100).extract(image, timeout_s=1)
        assert e.value.code == "PROVIDER_TIMEOUT" and e.value.status == 504

    def garbage(req):
        return httpx.Response(200, json={"choices": [{"message": {"content": "not json"}}]})

    async with _client(garbage) as c:
        with pytest.raises(ProviderError) as e:
            await OpenAIProvider(c, FAKE_KEY, "m", "https://x.invalid", 100).extract(image, timeout_s=1)
        assert e.value.code == "PROVIDER_BAD_OUTPUT"

    def no_tool(req):
        return httpx.Response(200, json={"content": [{"type": "text", "text": "sorry"}]})

    async with _client(no_tool) as c:
        with pytest.raises(ProviderError):
            await AnthropicProvider(c, FAKE_KEY, "m", "https://x.invalid", 100).extract(image, timeout_s=1)


# --- registry -------------------------------------------------------------


def _s(**kw) -> Settings:
    return Settings(_env_file=None, **kw)


def test_default_is_mock_without_keys() -> None:
    assert resolve_provider_name(_s()) == "mock"


@pytest.mark.parametrize(
    "kw, name",
    [
        ({"anthropic_api_key": FAKE_KEY}, "anthropic"),
        ({"openai_api_key": FAKE_KEY}, "openai"),
        ({"gemini_api_key": FAKE_KEY}, "gemini"),
        ({"anthropic_api_key": FAKE_KEY, "openai_api_key": FAKE_KEY}, "anthropic"),
        ({"anthropic_api_key": FAKE_KEY, "vision_provider": "mock"}, "mock"),
    ],
)
def test_auto_selection(kw, name) -> None:
    assert resolve_provider_name(_s(**kw)) == name


@pytest.mark.anyio
async def test_get_provider_models_and_unconfigured(image) -> None:
    async with httpx.AsyncClient() as c:
        p = get_provider(_s(anthropic_api_key=FAKE_KEY), c)
        assert isinstance(p, AnthropicProvider) and p.model == "claude-opus-5-5"
        p = get_provider(_s(anthropic_api_key=FAKE_KEY, vision_model="claude-sonnet-5-5"), c)
        assert p.model == "claude-sonnet-5-5"
        p = get_provider(_s(openai_api_key=FAKE_KEY, openai_model="vision-x"), c)
        assert isinstance(p, OpenAIProvider) and p.model == "vision-x"
        # explicit provider without key / model → safe failure, never a silent mock
        for kw in (
            {"vision_provider": "anthropic"},
            {"vision_provider": "openai", "openai_api_key": FAKE_KEY},
            {"vision_provider": "gemini"},
        ):
            p = get_provider(_s(**kw), c)
            assert isinstance(p, UnconfiguredProvider)
            with pytest.raises(ProviderError) as e:
                await p.extract(image, timeout_s=1)
            assert e.value.code == "PROVIDER_NOT_CONFIGURED"
        assert isinstance(get_provider(_s(), c), MockProvider)


def test_env_keys_read_from_environment(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)
    monkeypatch.setenv("GEMINI_MODEL", "g-model")
    s = Settings(_env_file=None)
    assert resolve_provider_name(s) == "gemini"
    assert s.gemini_api_key.get_secret_value() == FAKE_KEY
    assert FAKE_KEY not in repr(s)  # secrets never printed


@pytest.mark.anyio
async def test_mock_provider_lookup(image, tmp_path) -> None:
    from conftest import FIXTURES

    m = MockProvider(FIXTURES)
    out = await m.extract(image, timeout_s=1)
    assert RawExtraction.model_validate(out).rooms
    other = normalize_image(SAMPLE_PNG.read_bytes(), max_pixels=40_000_000, max_edge=600)
    with pytest.raises(ProviderError):
        await m.extract(other, timeout_s=1)
