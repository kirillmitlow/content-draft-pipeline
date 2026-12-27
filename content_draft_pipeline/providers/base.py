"""Базовые контракты LLM-провайдеров и провайдеров поиска изображений."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod

from content_draft_pipeline.models import GeneratedContent, ImageCandidate, PostTemplate, Topic


class ProviderError(RuntimeError):
    """Ошибка обращения к внешнему провайдеру или разбора ответа."""


class LLMProvider(ABC):
    """Интерфейс генерации структурированного черновика поста."""

    name: str = "base"

    @abstractmethod
    def generate(self, template: PostTemplate, topic: Topic) -> GeneratedContent:
        """Генерирует заголовок, текст и поисковый запрос для иллюстрации."""


class ImageSearchProvider(ABC):
    """Интерфейс подбора кандидатов изображений по текстовому запросу."""

    name: str = "base"

    @abstractmethod
    def search(self, query: str, limit: int = 3) -> list[ImageCandidate]:
        """Возвращает до ``limit`` подходящих изображений."""


def extract_json_object(raw_text: str) -> dict[str, str]:
    """Безопасно извлекает первый JSON-объект из ответа модели (без eval)."""
    start = raw_text.find("{")
    end = raw_text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ProviderError("Ответ модели не содержит JSON-объекта.")
    candidate = raw_text[start : end + 1]
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise ProviderError(f"Не удалось разобрать JSON из ответа модели: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ProviderError("Ожидался JSON-объект с полями title, text, image_query.")
    return {str(k): str(v) for k, v in parsed.items()}
