"""Anthropic / OpenAI / Gemini vision providers over their plain HTTP APIs.

- One request per call; no implicit retries (the extraction service owns the
  single repair retry and the end-to-end deadline).
- Schema-constrained output: Anthropic forced tool use, OpenAI ``json_schema``
  response format, Gemini ``responseJsonSchema``.
- Errors are mapped to :class:`ProviderError` with zh-TW messages; upstream
  bodies are never echoed.
- Not exercised against real endpoints in tests (``httpx.MockTransport`` only).
"""

from __future__ import annotations

import base64
import json
import logging
from typing import Any

import httpx

from ..images import PreparedImage
from .base import (
    SYSTEM_PROMPT,
    TOOL_NAME,
    ProviderError,
    raw_json_schema,
    user_prompt,
)

log = logging.getLogger(__name__)


def _b64(image: PreparedImage) -> str:
    return base64.b64encode(image.png).decode("ascii")


def _map_status(provider: str, resp: httpx.Response) -> ProviderError:
    log.warning("vision provider %s returned HTTP %s", provider, resp.status_code)
    if resp.status_code == 429:
        retry = resp.headers.get("retry-after")
        return ProviderError(
            "PROVIDER_RATE_LIMITED",
            "影像辨識服務暫時忙碌，請稍後再試。",
            status=503,
            retry_after=int(retry) if retry and retry.isdigit() else 30,
        )
    if resp.status_code in (401, 403):
        return ProviderError("PROVIDER_AUTH", "影像辨識服務設定有誤，請聯絡管理員。", status=503)
    if resp.status_code >= 500:
        return ProviderError("PROVIDER_UNAVAILABLE", "影像辨識服務暫時無法使用，請稍後再試。")
    return ProviderError("PROVIDER_REJECTED", "影像辨識服務無法處理這張圖片。")


async def _post(
    provider: str,
    client: httpx.AsyncClient,
    url: str,
    *,
    headers: dict[str, str],
    body: dict[str, Any],
    timeout_s: float,
) -> dict[str, Any]:
    try:
        resp = await client.post(url, headers=headers, json=body, timeout=timeout_s)
    except httpx.TimeoutException as e:
        raise ProviderError("PROVIDER_TIMEOUT", "影像辨識逾時，請稍後再試。", status=504) from e
    except httpx.HTTPError as e:
        log.warning("vision provider %s transport error: %s", provider, type(e).__name__)
        raise ProviderError("PROVIDER_UNAVAILABLE", "無法連線至影像辨識服務。") from e
    if resp.status_code != 200:
        raise _map_status(provider, resp)
    try:
        return resp.json()
    except ValueError as e:
        raise ProviderError("PROVIDER_BAD_RESPONSE", "影像辨識服務回應格式錯誤。") from e


def _bad_output() -> ProviderError:
    return ProviderError("PROVIDER_BAD_OUTPUT", "影像辨識結果格式錯誤。", status=502)


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, client: httpx.AsyncClient, api_key: str, model: str, base_url: str, max_tokens: int):
        self.client, self.api_key, self.model = client, api_key, model
        self.base_url, self.max_tokens = base_url.rstrip("/"), max_tokens

    def build_request(self, image: PreparedImage, repair_hint: str | None) -> tuple[str, dict, dict]:
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        body = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": SYSTEM_PROMPT,
            "tools": [
                {
                    "name": TOOL_NAME,
                    "description": "Report the observed floor plan in image pixel coordinates.",
                    "input_schema": raw_json_schema(),
                }
            ],
            "tool_choice": {"type": "tool", "name": TOOL_NAME},
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {"type": "base64", "media_type": "image/png", "data": _b64(image)},
                        },
                        {"type": "text", "text": user_prompt(image, repair_hint)},
                    ],
                }
            ],
        }
        return f"{self.base_url}/v1/messages", headers, body

    async def extract(
        self, image: PreparedImage, *, timeout_s: float, repair_hint: str | None = None
    ) -> dict[str, Any]:
        url, headers, body = self.build_request(image, repair_hint)
        data = await _post(self.name, self.client, url, headers=headers, body=body, timeout_s=timeout_s)
        for block in data.get("content", []):
            if (
                block.get("type") == "tool_use"
                and block.get("name") == TOOL_NAME
                and isinstance(block.get("input"), dict)
            ):
                return block["input"]
        raise _bad_output()


class OpenAIProvider:
    name = "openai"

    def __init__(self, client: httpx.AsyncClient, api_key: str, model: str, base_url: str, max_tokens: int):
        self.client, self.api_key, self.model = client, api_key, model
        self.base_url, self.max_tokens = base_url.rstrip("/"), max_tokens

    def _headers(self) -> dict[str, str]:
        return {"authorization": f"Bearer {self.api_key}", "content-type": "application/json"}

    async def responses(self, body: dict, timeout_s: float) -> dict:
        return await _post(
            self.name,
            self.client,
            f"{self.base_url}/v1/responses",
            headers=self._headers(),
            body=body,
            timeout_s=timeout_s,
        )

    def build_request(self, image: PreparedImage, repair_hint: str | None) -> tuple[str, dict, dict]:
        headers = self._headers()
        body = {
            "model": self.model,
            "max_completion_tokens": self.max_tokens,
            "store": False,  # no stored completion (distillation/evals) for uploaded plans
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user_prompt(image, repair_hint)},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/png;base64,{_b64(image)}", "detail": "high"},
                        },
                    ],
                },
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": TOOL_NAME, "schema": raw_json_schema(), "strict": False},
            },
        }
        return f"{self.base_url}/v1/chat/completions", headers, body

    async def extract(
        self, image: PreparedImage, *, timeout_s: float, repair_hint: str | None = None
    ) -> dict[str, Any]:
        url, headers, body = self.build_request(image, repair_hint)
        data = await _post(self.name, self.client, url, headers=headers, body=body, timeout_s=timeout_s)
        try:
            content = data["choices"][0]["message"]["content"]
            out = json.loads(content)
        except (KeyError, IndexError, TypeError, ValueError) as e:
            raise _bad_output() from e
        if not isinstance(out, dict):
            raise _bad_output()
        return out


class GeminiProvider:
    name = "gemini"

    def __init__(self, client: httpx.AsyncClient, api_key: str, model: str, base_url: str, max_tokens: int):
        self.client, self.api_key, self.model = client, api_key, model
        self.base_url, self.max_tokens = base_url.rstrip("/"), max_tokens

    def build_request(self, image: PreparedImage, repair_hint: str | None) -> tuple[str, dict, dict]:
        headers = {"x-goog-api-key": self.api_key, "content-type": "application/json"}
        body = {
            "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"inlineData": {"mimeType": "image/png", "data": _b64(image)}},
                        {"text": user_prompt(image, repair_hint)},
                    ],
                }
            ],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": raw_json_schema(),
                "maxOutputTokens": self.max_tokens,
            },
        }
        return f"{self.base_url}/v1beta/models/{self.model}:generateContent", headers, body

    async def extract(
        self, image: PreparedImage, *, timeout_s: float, repair_hint: str | None = None
    ) -> dict[str, Any]:
        url, headers, body = self.build_request(image, repair_hint)
        data = await _post(self.name, self.client, url, headers=headers, body=body, timeout_s=timeout_s)
        try:
            parts = data["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts)
            out = json.loads(text)
        except (KeyError, IndexError, TypeError, ValueError) as e:
            raise _bad_output() from e
        if not isinstance(out, dict):
            raise _bad_output()
        return out
