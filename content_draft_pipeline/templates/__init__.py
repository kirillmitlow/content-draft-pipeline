"""Загрузка, валидация и реестр шаблонов постов content-draft-pipeline."""

from __future__ import annotations

import json
from pathlib import Path

from content_draft_pipeline.models import PostTemplate

BUILTIN_TEMPLATES_DIR = Path(__file__).resolve().parent


def load_template_file(path: Path) -> PostTemplate:
    """Читает JSON-файл шаблона и проверяет обязательные поля."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Шаблон {path.name} должен быть JSON-объектом.")

    system = raw.get("system") or {}
    user = raw.get("user") or {}
    template_id = str(raw.get("template_id", "")).strip()
    role = str(system.get("role", "")).strip()
    if not template_id:
        raise ValueError(f"В шаблоне {path.name} отсутствует обязательное поле template_id.")
    if not role:
        raise ValueError(f"В шаблоне {path.name} отсутствует обязательное поле system.role.")

    example_raw = system.get("examples")
    example = example_raw if isinstance(example_raw, dict) else {}

    return PostTemplate(
        template_id=template_id,
        version=str(raw.get("version", "1.0")),
        name=str(raw.get("name", template_id)),
        description=str(raw.get("description", "")),
        role=role,
        instructions=tuple(str(item) for item in system.get("instructions", ())),
        restrictions=tuple(str(item) for item in system.get("restrictions", ())),
        output_instructions=tuple(str(item) for item in system.get("output_instructions", ())),
        example={str(k): str(v) for k, v in example.items()},
        user_prompt=str(user.get("prompt", "Подготовь черновик поста на указанную тему.")),
    )


class TemplateRegistry:
    """Реестр шаблонов из встроенного каталога и (опционально) пользовательской папки."""

    def __init__(self, directory: Path | None = None) -> None:
        self.directory = Path(directory) if directory is not None else BUILTIN_TEMPLATES_DIR
        self._templates: dict[str, PostTemplate] = {}
        self.reload()

    def reload(self) -> None:
        """Перечитывает все *.json шаблоны из директории."""
        if not self.directory.is_dir():
            raise FileNotFoundError(f"Каталог шаблонов не найден: {self.directory}")
        loaded: dict[str, PostTemplate] = {}
        for path in sorted(self.directory.glob("*.json")):
            template = load_template_file(path)
            if template.template_id in loaded:
                raise ValueError(f"Дублирующийся template_id: {template.template_id}")
            loaded[template.template_id] = template
        self._templates = loaded

    def list(self) -> list[PostTemplate]:
        """Возвращает отсортированный список доступных шаблонов."""
        return [self._templates[key] for key in sorted(self._templates)]

    def get(self, template_id: str) -> PostTemplate:
        """Возвращает шаблон по идентификатору или бросает KeyError."""
        if template_id not in self._templates:
            available = ", ".join(sorted(self._templates))
            raise KeyError(
                f"Неизвестный шаблон '{template_id}'. Доступные: {available}"
            )
        return self._templates[template_id]


__all__ = ["BUILTIN_TEMPLATES_DIR", "TemplateRegistry", "load_template_file"]
