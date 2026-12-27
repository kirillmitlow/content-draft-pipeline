"""Фабрика провайдеров генерации текста и поиска изображений."""

from __future__ import annotations

from content_draft_pipeline.providers.base import (
    ImageSearchProvider,
    LLMProvider,
    ProviderError,
    extract_json_object,
)
from content_draft_pipeline.providers.mock import MockImageProvider, MockLLMProvider, MockProvider
from content_draft_pipeline.providers.yandex import YandexImageProvider, YandexLLMProvider


def build_providers(name: str = "mock") -> tuple[LLMProvider, ImageSearchProvider]:
    """Создаёт пару ``(llm_provider, image_provider)`` по имени."""
    normalized = name.strip().lower()
    if normalized == "mock":
        return MockLLMProvider(), MockImageProvider()
    if normalized == "yandex":
        return YandexLLMProvider(), YandexImageProvider()
    raise ValueError(f"Неизвестный провайдер '{name}'. Доступные: mock, yandex")


__all__ = [
    "ImageSearchProvider",
    "LLMProvider",
    "MockImageProvider",
    "MockLLMProvider",
    "MockProvider",
    "ProviderError",
    "YandexImageProvider",
    "YandexLLMProvider",
    "build_providers",
    "extract_json_object",
]
