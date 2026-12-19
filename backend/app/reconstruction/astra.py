"""OpenAI "astra" reconstruction provider over the plain HTTP Responses API.

- Model from ``ASTRA_MODEL`` (default ``gpt-6.3-astra``), key ``OPENAI_API_KEY``.
- One request per job; no implicit retries (jobs are expensive — the user
  retries explicitly and failures are refunded).
- Structured output via ``text.format = json_schema`` with
  :class:`~.base.ReconstructionOutput`; token usage is recorded for cost
  reconciliation against docs/PRICING.md.
- Not exercised against the real endpoint in tests (``httpx.MockTransport``).
"""

from __future__ import annotations

import base64
import json
from typing import Any

import httpx

from ..vision.base import ProviderError
from ..vision.http_providers import _post
from .base import (
    SCHEMA_NAME,
    SYSTEM_PROMPT,
    ProviderOutput,
    ReconstructionRequest,
    output_json_schema,
    user_prompt,
)


def _bad_output() -> ProviderError:
    return ProviderError("RECONSTRUCTION_BAD_OUTPUT", "3D 重建結果格式錯誤。", status=502)


class OpenAIAstraReconstructionProvider:
    name = "openai_astra"

    def __init__(self, client: httpx.AsyncClient, api_key: str, model: str, base_url: str, max_tokens: int):
        self.client, self.api_key, self.model = client, api_key, model
        self.base_url, self.max_tokens = base_url.rstrip("/"), max_tokens

    def build_request(self, req: ReconstructionRequest) -> tuple[str, dict, dict]:
        headers = {"authorization": f"Bearer {self.api_key}", "content-type": "application/json"}
        content: list[dict[str, Any]] = [{"type": "input_text", "text": user_prompt(req)}]
        for frame in req.frames:
            data = base64.b64encode(frame.data).decode("ascii")
            content.append(
                {
                    "type": "input_image",
                    "image_url": f"data:{frame.media_type};base64,{data}",
                    "detail": "high",
                }
            )
        body = {
            "model": self.model,
            "instructions": SYSTEM_PROMPT,
            "input": [{"role": "user", "content": content}],
            "max_output_tokens": self.max_tokens,
            "store": False,  # don't keep the response (and its images) for later retrieval
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": SCHEMA_NAME,
                    "schema": output_json_schema(),
                    "strict": False,
                }
            },
        }
        return f"{self.base_url}/v1/responses", headers, body

    async def reconstruct(self, req: ReconstructionRequest, *, timeout_s: float) -> ProviderOutput:
        url, headers, body = self.build_request(req)
        data = await _post(self.name, self.client, url, headers=headers, body=body, timeout_s=timeout_s)
        text = data.get("output_text")
        if not isinstance(text, str):
            parts = [
                c.get("text", "")
                for item in data.get("output", []) or []
                if isinstance(item, dict) and item.get("type") == "message"
                for c in item.get("content", []) or []
                if isinstance(c, dict) and c.get("type") == "output_text"
            ]
            text = "".join(parts)
        try:
            out = json.loads(text)
        except (TypeError, ValueError) as e:
            raise _bad_output() from e
        if not isinstance(out, dict):
            raise _bad_output()
        usage = data.get("usage") or {}
        return ProviderOutput(
            data=out,
            usage={
                k: int(usage[k])
                for k in ("input_tokens", "output_tokens")
                if isinstance(usage.get(k), int | float)
            },
        )
