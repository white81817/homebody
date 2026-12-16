"""Provider selection from settings (keys and models from env only)."""

from __future__ import annotations

import httpx

from ..config import Settings
from .base import VisionProvider, not_configured
from .http_providers import AnthropicProvider, GeminiProvider, OpenAIProvider
from .mock import MockProvider


def resolve_provider_name(settings: Settings) -> str:
    if settings.vision_provider != "auto":
        return settings.vision_provider
    if settings.anthropic_api_key:
        return "anthropic"
    if settings.openai_api_key:
        return "openai"
    if settings.gemini_api_key:
        return "gemini"
    return "mock"


class UnconfiguredProvider:
    """Placeholder that fails every call with a safe error (missing key/model)."""

    def __init__(self, name: str, model: str):
        self.name = name
        self.model = model

    async def extract(self, image, *, timeout_s, repair_hint=None):
        raise not_configured(self.name)


def get_provider(settings: Settings, client: httpx.AsyncClient) -> VisionProvider:
    name = resolve_provider_name(settings)
    tokens = settings.vision_max_output_tokens
    if name == "mock":
        return MockProvider(
            settings.mock_fixtures_dir,
            delay_ms=settings.mock_delay_ms,
            fallback_sample=settings.mock_fallback_sample,
        )
    if name == "anthropic":
        model = settings.vision_model or settings.anthropic_model
        if not settings.anthropic_api_key:
            return UnconfiguredProvider(name, model)
        return AnthropicProvider(
            client,
            settings.anthropic_api_key.get_secret_value(),
            model,
            settings.anthropic_base_url,
            tokens,
        )
    if name == "openai":
        model = settings.vision_model or settings.openai_model
        if not settings.openai_api_key or not model:
            return UnconfiguredProvider(name, model or "unset")
        return OpenAIProvider(
            client,
            settings.openai_api_key.get_secret_value(),
            model,
            settings.openai_base_url,
            tokens,
        )
    if name == "gemini":
        model = settings.vision_model or settings.gemini_model
        if not settings.gemini_api_key or not model:
            return UnconfiguredProvider(name, model or "unset")
        return GeminiProvider(
            client,
            settings.gemini_api_key.get_secret_value(),
            model,
            settings.gemini_base_url,
            tokens,
        )
    raise ValueError(f"unknown provider {name}")  # pragma: no cover
