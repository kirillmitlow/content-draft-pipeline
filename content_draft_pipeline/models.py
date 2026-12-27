"""Модели предметной области content-draft-pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


def utc_now_iso() -> str:
    """Возвращает текущее время в UTC в формате ISO 8601."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class ReviewStatus(str, Enum):
    """Статус обязательной проверки черновика человеком."""

    DRAFT = "draft"
    EDITED = "edited"
    APPROVED = "approved"
    REJECTED = "rejected"


@dataclass(frozen=True)
class Topic:
    """Входная тема для генерации черновика."""

    title: str
    audience: str = "широкая аудитория"
    notes: str = ""

    def __post_init__(self) -> None:
        if not self.title.strip():
            raise ValueError("Тема поста не может быть пустой.")


@dataclass(frozen=True)
class PostTemplate:
    """Структурированный шаблон генерации поста."""

    template_id: str
    version: str
    name: str
    description: str
    role: str
    instructions: tuple[str, ...] = ()
    restrictions: tuple[str, ...] = ()
    output_instructions: tuple[str, ...] = ()
    example: dict[str, str] = field(default_factory=dict)
    user_prompt: str = "Подготовь черновик поста на указанную тему."

    def build_prompts(self, topic: Topic) -> dict[str, str]:
        """Собирает системный и пользовательский промпты для LLM-провайдера."""
        system_lines = [self.role]
        if self.instructions:
            system_lines.append("Инструкции:")
            system_lines.extend(f"- {item}" for item in self.instructions)
        if self.restrictions:
            system_lines.append("Ограничения:")
            system_lines.extend(f"- {item}" for item in self.restrictions)
        if self.example:
            system_lines.append("Пример структуры ответа:")
            system_lines.append(
                f"- title: {self.example.get('title', '')}\n"
                f"- text: {self.example.get('text', '')}\n"
                f"- image_query: {self.example.get('image_query', '')}"
            )
        if self.output_instructions:
            system_lines.append("Формат вывода:")
            system_lines.extend(f"- {item}" for item in self.output_instructions)

        user_lines = [
            self.user_prompt,
            f"Тема: {topic.title}",
            f"Аудитория: {topic.audience}",
        ]
        if topic.notes.strip():
            user_lines.append(f"Дополнительные заметки: {topic.notes.strip()}")

        return {
            "system": "\n".join(system_lines),
            "user": "\n".join(user_lines),
        }


@dataclass(frozen=True)
class GeneratedContent:
    """Результат работы LLM-провайдера до проверки человеком."""

    title: str
    text: str
    image_query: str = ""
    raw_provider: str = "unknown"


@dataclass(frozen=True)
class ImageCandidate:
    """Кандидат иллюстрации от провайдера поиска изображений."""

    url: str
    alt: str = ""
    source: str = "unknown"


@dataclass
class Draft:
    """Черновик поста, проходящий ручное ревью перед экспортом."""

    topic: str
    template_id: str
    title: str
    text: str
    image_query: str = ""
    image_url: str = ""
    status: ReviewStatus = ReviewStatus.DRAFT
    review_note: str = ""
    provider: str = "mock"
    audience: str = "широкая аудитория"
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)
    reviewed_at: str | None = None
    id: int | None = None

    def to_dict(self) -> dict[str, Any]:
        """Сериализация черновика в словарь (совместимо с JSON)."""
        return {
            "id": self.id,
            "topic": self.topic,
            "template_id": self.template_id,
            "title": self.title,
            "text": self.text,
            "image_query": self.image_query,
            "image_url": self.image_url,
            "status": self.status.value,
            "review_note": self.review_note,
            "provider": self.provider,
            "audience": self.audience,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "reviewed_at": self.reviewed_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Draft:
        """Восстановление черновика из словаря."""
        return cls(
            id=data.get("id"),
            topic=str(data["topic"]),
            template_id=str(data["template_id"]),
            title=str(data["title"]),
            text=str(data["text"]),
            image_query=str(data.get("image_query", "")),
            image_url=str(data.get("image_url", "")),
            status=ReviewStatus(data.get("status", ReviewStatus.DRAFT.value)),
            review_note=str(data.get("review_note", "")),
            provider=str(data.get("provider", "mock")),
            audience=str(data.get("audience", "широкая аудитория")),
            created_at=str(data.get("created_at") or utc_now_iso()),
            updated_at=str(data.get("updated_at") or utc_now_iso()),
            reviewed_at=data.get("reviewed_at"),
        )

    def to_markdown(self) -> str:
        """Форматирование черновика в Markdown с метаданными ревью."""
        lines = [
            "---",
            f"id: {self.id if self.id is not None else 'unsaved'}",
            f"template: {self.template_id}",
            f"status: {self.status.value}",
            f"topic: {self.topic}",
            f"audience: {self.audience}",
            f"provider: {self.provider}",
            f"created_at: {self.created_at}",
            f"updated_at: {self.updated_at}",
        ]
        if self.reviewed_at:
            lines.append(f"reviewed_at: {self.reviewed_at}")
        if self.review_note:
            lines.append(f"review_note: {self.review_note}")
        if self.image_query:
            lines.append(f"image_query: {self.image_query}")
        if self.image_url:
            lines.append(f"image_url: {self.image_url}")
        lines.extend([
            "---",
            "",
            f"# {self.title}",
            "",
            self.text.strip(),
            "",
        ])
        if self.image_url:
            alt = self.image_query or self.title
            lines.append(f"![{alt}]({self.image_url})")
            lines.append("")
        return "\n".join(lines)
