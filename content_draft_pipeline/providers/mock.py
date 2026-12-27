"""Встроенный офлайн-провайдер для демонстрации и тестов без API-ключей."""

from __future__ import annotations

import hashlib
from urllib.parse import quote_plus

from content_draft_pipeline.models import GeneratedContent, ImageCandidate, PostTemplate, Topic
from content_draft_pipeline.providers.base import ImageSearchProvider, LLMProvider


class MockLLMProvider(LLMProvider):
    """Детерминированный генератор черновиков по шаблону без сети и ключей."""

    name = "mock"

    def generate(self, template: PostTemplate, topic: Topic) -> GeneratedContent:
        clean_title = topic.title.strip()
        notes = topic.notes.strip()
        notes_suffix = f" Учтённые заметки: {notes}" if notes else ""

        if template.template_id == "news":
            title = f"Новость: {clean_title}"
            text = (
                f"Главная новость: {clean_title}. Материал подготовлен для аудитории "
                f"«{topic.audience}».{notes_suffix}\n\n"
                "Короткий контекст: перед публикацией проверьте даты, факты и ссылки "
                "из первоисточника.\n\n"
                "Как это отразится на ваших текущих задачах?"
            )
            image_query = f"editorial news {clean_title}"
        elif template.template_id == "breakdown":
            title = f"Разбор: {clean_title}"
            text = (
                f"Коротко о сути: тема «{clean_title}» разбирается простым языком "
                f"для аудитории «{topic.audience}».{notes_suffix}\n\n"
                "Как это устроено: разделите процесс на входные данные, правило обработки "
                "и финальное решение человека — так проще находить слабые места.\n\n"
                "Что сделать дальше: выберите один шаг из разбора и проверьте его на "
                "небольшом тестовом примере."
            )
            image_query = f"clean diagram concept {clean_title}"
        elif template.template_id == "announcement":
            title = f"Анонс: {clean_title}"
            text = (
                f"Запускаем новое обновление по теме «{clean_title}».{notes_suffix}\n\n"
                f"Польза для аудитории «{topic.audience}»: понятная структура постов, "
                "единые ограничения качества и обязательный этап ручной проверки.\n\n"
                "Следующий шаг: просмотрите черновик, при необходимости внесите правки "
                "и подтвердите статус вручную."
            )
            image_query = f"minimal announcement banner {clean_title}"
        else:
            title = f"Заметка: {clean_title}"
            text = (
                f"{clean_title} — рабочая мысль для аудитории «{topic.audience}»."
                f"{notes_suffix}\n\n"
                "Перед публикацией стоит перечитать черновик вслух и убрать лишние вводные."
            )
            image_query = f"minimal notebook {clean_title}"

        return GeneratedContent(
            title=title,
            text=text,
            image_query=image_query[:80],
            raw_provider=self.name,
        )


class MockImageProvider(ImageSearchProvider):
    """Офлайн-заглушка подбора иллюстраций (возвращает детерминированные URL-плейсхолдеры)."""

    name = "mock"

    def search(self, query: str, limit: int = 3) -> list[ImageCandidate]:
        count = max(0, min(limit, 5))
        if count == 0:
            return []
        digest = hashlib.sha256(query.encode("utf-8")).hexdigest()[:8]
        encoded = quote_plus(query.strip() or "draft")
        return [
            ImageCandidate(
                url=f"https://example.invalid/content-draft-pipeline/{digest}-{idx + 1}.png?q={encoded}",
                alt=f"Иллюстрация #{idx + 1}: {query.strip() or 'без запроса'}",
                source=self.name,
            )
            for idx in range(count)
        ]


class MockProvider:
    """Удобная обёртка, объединяющая MockLLMProvider и MockImageProvider."""

    def __init__(self) -> None:
        self.llm = MockLLMProvider()
        self.images = MockImageProvider()
