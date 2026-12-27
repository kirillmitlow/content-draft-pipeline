"""Конвейер content-draft-pipeline: генерация → ручное ревью → экспорт."""

from __future__ import annotations

import json
from pathlib import Path

from content_draft_pipeline.models import Draft, ReviewStatus, Topic, utc_now_iso
from content_draft_pipeline.providers.base import ImageSearchProvider, LLMProvider
from content_draft_pipeline.storage import DraftStore
from content_draft_pipeline.templates import TemplateRegistry


class DraftPipeline:
    """Координирует шаблоны, провайдеры и хранилище черновиков.

    Автоматическая публикация намеренно отсутствует: любой черновик
    создаётся в статусе ``draft`` и требует явного решения человека.
    """

    def __init__(
        self,
        llm_provider: LLMProvider,
        image_provider: ImageSearchProvider,
        templates: TemplateRegistry | None = None,
        store: DraftStore | None = None,
    ) -> None:
        self.llm_provider = llm_provider
        self.image_provider = image_provider
        self.templates = templates or TemplateRegistry()
        self.store = store

    def generate(
        self,
        topic: Topic | str,
        template_id: str,
        *,
        image_limit: int = 1,
    ) -> Draft:
        """Генерирует новый черновик в статусе ``draft`` и при наличии store сохраняет его."""
        topic_obj = topic if isinstance(topic, Topic) else Topic(title=topic)
        template = self.templates.get(template_id)
        generated = self.llm_provider.generate(template, topic_obj)

        image_url = ""
        if generated.image_query and image_limit > 0:
            candidates = self.image_provider.search(generated.image_query, limit=image_limit)
            if candidates:
                image_url = candidates[0].url

        draft = Draft(
            topic=topic_obj.title,
            template_id=template.template_id,
            title=generated.title,
            text=generated.text,
            image_query=generated.image_query,
            image_url=image_url,
            status=ReviewStatus.DRAFT,
            provider=generated.raw_provider,
            audience=topic_obj.audience,
        )
        if self.store is not None:
            self.store.add(draft)
        return draft

    def apply_review(
        self,
        draft: Draft,
        status: ReviewStatus,
        *,
        new_title: str | None = None,
        new_text: str | None = None,
        note: str = "",
    ) -> Draft:
        """Фиксирует решение человека (правка, одобрение или отклонение)."""
        if new_title is not None:
            cleaned_title = new_title.strip()
            if not cleaned_title:
                raise ValueError("Новый заголовок не может быть пустым.")
            draft.title = cleaned_title
        if new_text is not None:
            cleaned_text = new_text.strip()
            if not cleaned_text:
                raise ValueError("Новый текст черновика не может быть пустым.")
            draft.text = cleaned_text

        draft.status = status
        if note.strip():
            draft.review_note = note.strip()
        draft.reviewed_at = utc_now_iso()
        draft.updated_at = draft.reviewed_at

        if self.store is not None and draft.id is not None:
            self.store.update(draft)
        return draft

    @staticmethod
    def render(draft: Draft, fmt: str = "md") -> str:
        """Форматирует черновик в Markdown (``md``) или JSON (``json``)."""
        normalized = fmt.strip().lower()
        if normalized in ("md", "markdown"):
            return draft.to_markdown()
        if normalized == "json":
            return json.dumps(draft.to_dict(), ensure_ascii=False, indent=2) + "\n"
        raise ValueError(f"Неподдерживаемый формат '{fmt}'. Используйте md или json.")

    def export(self, draft: Draft, out_path: str | Path, fmt: str = "md") -> Path:
        """Сохраняет черновик в файл в формате Markdown или JSON."""
        target = Path(out_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.render(draft, fmt=fmt), encoding="utf-8")
        return target
