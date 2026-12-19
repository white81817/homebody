"""Reconstruction provider selection (keys and model from env only)."""

from __future__ import annotations

import httpx

from ..config import Settings
from ..vision.base import ProviderError
from .astra import OpenAIAstraReconstructionProvider
from .base import ProviderOutput, ReconstructionProvider, ReconstructionRequest
from .mock import MockReconstructionProvider


class UnconfiguredReconstructionProvider:
    def __init__(self, name: str, model: str):
        self.name, self.model = name, model

    async def reconstruct(self, req: ReconstructionRequest, *, timeout_s: float) -> ProviderOutput:
        raise ProviderError("PROVIDER_NOT_CONFIGURED", "3D 重建服務尚未設定完成。", status=503)


def resolve_reconstruction_provider(settings: Settings) -> str:
    if settings.reconstruction_provider != "auto":
        return settings.reconstruction_provider
    return "openai_astra" if settings.openai_api_key else "mock"


def get_reconstruction_provider(settings: Settings, client: httpx.AsyncClient) -> ReconstructionProvider:
    name = resolve_reconstruction_provider(settings)
    if name == "mock":
        return MockReconstructionProvider(settings.mock_fixtures_dir, delay_ms=settings.mock_delay_ms)
    if not settings.openai_api_key:
        return UnconfiguredReconstructionProvider(name, settings.astra_model)
    return OpenAIAstraReconstructionProvider(
        client,
        settings.openai_api_key.get_secret_value(),
        settings.astra_model,
        settings.openai_base_url,
        settings.astra_max_output_tokens,
    )
