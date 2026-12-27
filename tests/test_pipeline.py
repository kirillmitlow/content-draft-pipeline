"""Автотесты content-draft-pipeline v1.0 на встроенном MockProvider (без сети и API-ключей)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from content_draft_pipeline import DraftPipeline, DraftStore, ReviewStatus, TemplateRegistry, Topic
from content_draft_pipeline.bot import ReviewBotAdapter
from content_draft_pipeline.providers import MockProvider, ProviderError, extract_json_object


def _make_pipeline(db_path: Path) -> tuple[DraftPipeline, DraftStore]:
    store = DraftStore(db_path)
    mock = MockProvider()
    pipeline = DraftPipeline(
        llm_provider=mock.llm,
        image_provider=mock.images,
        templates=TemplateRegistry(),
        store=store,
    )
    return pipeline, store


def test_builtin_templates_loaded_and_build_prompts() -> None:
    registry = TemplateRegistry()
    ids = {tpl.template_id for tpl in registry.list()}
    assert {"news", "breakdown", "announcement", "note"}.issubset(ids)

    prompts = registry.get("breakdown").build_prompts(
        Topic(title="Очереди задач в Python", audience="разработчики", notes="коротко")
    )
    assert "Очереди задач в Python" in prompts["user"]
    assert "разработчики" in prompts["user"]
    assert "коротко" in prompts["user"]
    assert "Инструкции:" in prompts["system"]


def test_generate_creates_draft_with_mock_image(tmp_path: Path) -> None:
    pipeline, store = _make_pipeline(tmp_path / "drafts.db")
    try:
        draft = pipeline.generate("Локальный поиск по заметкам", "news")
        assert draft.id is not None
        assert draft.status is ReviewStatus.DRAFT
        assert draft.provider == "mock"
        assert draft.image_query
        assert draft.image_url.startswith("https://example.invalid/content-draft-pipeline/")
        assert store.get(draft.id).title == draft.title
    finally:
        store.close()


def test_review_edit_approve_and_reject_cycle(tmp_path: Path) -> None:
    pipeline, store = _make_pipeline(tmp_path / "drafts.db")
    try:
        draft = pipeline.generate("Правки в редакторе", "note")
        assert draft.id is not None

        edited = pipeline.apply_review(
            draft,
            ReviewStatus.EDITED,
            new_title="Обновлённый заголовок",
            new_text="Первый абзац после ручной правки.",
            note="Убраны лишние вводные",
        )
        assert edited.status is ReviewStatus.EDITED
        assert edited.reviewed_at is not None

        approved = pipeline.apply_review(edited, ReviewStatus.APPROVED, note="Готово")
        assert store.get(draft.id).status is ReviewStatus.APPROVED
        assert store.get(draft.id).review_note == "Готово"

        second = pipeline.generate("Сомнительная тема", "announcement")
        rejected = pipeline.apply_review(second, ReviewStatus.REJECTED, note="Нет источника")
        assert [d.id for d in store.list(status=ReviewStatus.REJECTED)] == [rejected.id]
        assert [d.id for d in store.list(status=ReviewStatus.APPROVED)] == [approved.id]
    finally:
        store.close()


def test_export_markdown_and_json(tmp_path: Path) -> None:
    pipeline, store = _make_pipeline(tmp_path / "drafts.db")
    try:
        draft = pipeline.generate("Экспорт в файлы", "breakdown")
        pipeline.apply_review(draft, ReviewStatus.APPROVED, note="Проверено")

        md_path = pipeline.export(draft, tmp_path / "out" / "post.md", fmt="md")
        json_path = pipeline.export(draft, tmp_path / "out" / "post.json", fmt="json")

        md_text = md_path.read_text(encoding="utf-8")
        assert "status: approved" in md_text
        assert f"# {draft.title}" in md_text
        assert "![{}".format(draft.image_query) in md_text

        data = json.loads(json_path.read_text(encoding="utf-8"))
        assert data["status"] == "approved"
        assert data["template_id"] == "breakdown"
        assert data["title"] == draft.title
    finally:
        store.close()


def test_extract_json_object_is_safe() -> None:
    parsed = extract_json_object(
        'Вот ответ:\n{"title": "Тест", "text": "Абзац", "image_query": "desk"}\nГотово.'
    )
    assert parsed == {"title": "Тест", "text": "Абзац", "image_query": "desk"}

    with pytest.raises(ProviderError):
        extract_json_object("{'title': 'невалидный python dict вместо json'}")


def test_storage_handles_special_chars_and_missing_id(tmp_path: Path) -> None:
    pipeline, store = _make_pipeline(tmp_path / "drafts.db")
    try:
        risky_topic = "Тест'); DROP TABLE drafts; --"
        draft = pipeline.generate(risky_topic, "news")
        assert draft.id is not None
        assert store.get(draft.id).topic == risky_topic

        with pytest.raises(KeyError):
            store.get(9999)
        store.delete(draft.id)
        with pytest.raises(KeyError):
            store.get(draft.id)
    finally:
        store.close()


def test_bot_adapter_template_menu_and_manual_review(tmp_path: Path) -> None:
    pipeline, store = _make_pipeline(tmp_path / "drafts.db")
    try:
        adapter = ReviewBotAdapter(pipeline=pipeline, admin_id=42)
        assert "администратору" in adapter.handle_command(999, "/start")

        menu = adapter.template_menu()
        assert any(btn.callback_data == "tpl:news" for btn in menu)

        reply, _ = adapter.handle_callback(42, "tpl:news")
        assert "Новость" in reply

        draft, review_buttons = adapter.handle_topic_text(42, "Обзор релиза")
        assert draft.status is ReviewStatus.DRAFT
        assert {btn.callback_data for btn in review_buttons} == {
            f"review:{draft.id}:approved",
            f"review:{draft.id}:rejected",
            f"review:{draft.id}:draft",
        }

        status_msg, _ = adapter.handle_callback(42, f"review:{draft.id}:approved")
        assert "approved" in status_msg
        assert store.get(draft.id).status is ReviewStatus.APPROVED
    finally:
        store.close()


def test_cli_end_to_end_smoke(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parent.parent
    db_file = tmp_path / "cli.db"
    out_md = tmp_path / "post.md"
    out_json = tmp_path / "post.json"

    templates_proc = subprocess.run(
        [sys.executable, "-m", "content_draft_pipeline", "templates"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "news" in templates_proc.stdout
    assert "breakdown" in templates_proc.stdout

    create_proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "content_draft_pipeline",
            "--db",
            str(db_file),
            "--provider",
            "mock",
            "create",
            "--topic",
            "Запуск content-draft-pipeline v1.0",
            "--template",
            "announcement",
            "--decision",
            "approved",
            "--note",
            "Проверено в smoke-тесте",
            "--format",
            "md",
            "--out",
            str(out_md),
        ],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "status=approved" in create_proc.stdout
    assert out_md.exists()
    assert "Запуск content-draft-pipeline v1.0" in out_md.read_text(encoding="utf-8")

    export_proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "content_draft_pipeline",
            "--db",
            str(db_file),
            "export",
            "1",
            "--format",
            "json",
            "--out",
            str(out_json),
        ],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=True,
    )
    assert export_proc.returncode == 0
    exported = json.loads(out_json.read_text(encoding="utf-8"))
    assert exported["status"] == "approved"
    assert exported["review_note"] == "Проверено в smoke-тесте"
