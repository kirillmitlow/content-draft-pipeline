"""CLI-интерфейс content-draft-pipeline: тема + шаблон → черновик → ревью → экспорт."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Sequence

from content_draft_pipeline.models import Draft, ReviewStatus, Topic
from content_draft_pipeline.pipeline import DraftPipeline
from content_draft_pipeline.providers import ProviderError, build_providers
from content_draft_pipeline.storage import DraftStore
from content_draft_pipeline.templates import TemplateRegistry


def _default_db_path() -> str:
    return os.environ.get("CONTENT_DRAFT_DB_PATH", "content_drafts.db")


def _default_provider() -> str:
    return os.environ.get("CONTENT_DRAFT_PROVIDER", "mock")


def _print_draft_preview(draft: Draft) -> None:
    print(f"=== Черновик #{draft.id if draft.id is not None else '-'} [{draft.status.value}] ===")
    print(f"Шаблон:    {draft.template_id}")
    print(f"Тема:      {draft.topic}")
    print(f"Провайдер: {draft.provider}")
    print(f"Заголовок: {draft.title}")
    print("-" * 40)
    print(draft.text)
    print("-" * 40)
    if draft.image_query:
        print(f"Запрос изображения: {draft.image_query}")
    if draft.image_url:
        print(f"Кандидат обложки:   {draft.image_url}")
    if draft.review_note:
        print(f"Комментарий ревью:  {draft.review_note}")


def _interactive_review(pipeline: DraftPipeline, draft: Draft) -> Draft:
    _print_draft_preview(draft)
    print("\nРешение редактора: [a] одобрить, [e] отредактировать, [r] отклонить, [s] оставить draft")
    choice = input("Ваш выбор [a/e/r/s]: ").strip().lower()
    if choice == "a":
        note = input("Комментарий (необязательно): ").strip()
        return pipeline.apply_review(draft, ReviewStatus.APPROVED, note=note)
    if choice == "r":
        note = input("Причина отклонения (необязательно): ").strip()
        return pipeline.apply_review(draft, ReviewStatus.REJECTED, note=note)
    if choice == "e":
        new_title = input("Новый заголовок (Enter — оставить прежний): ").strip()
        print("Введите новый текст (завершите пустой строкой; Enter сразу — оставить прежний):")
        lines: list[str] = []
        while True:
            line = input()
            if line == "":
                break
            lines.append(line)
        new_text = "\n\n".join(lines) if lines else None
        note = input("Комментарий к правке (необязательно): ").strip()
        return pipeline.apply_review(
            draft,
            ReviewStatus.EDITED,
            new_title=new_title or None,
            new_text=new_text,
            note=note,
        )
    return draft


def _apply_review_flags(
    pipeline: DraftPipeline,
    draft: Draft,
    args: argparse.Namespace,
) -> Draft:
    new_title: str | None = args.title
    new_text: str | None = args.text
    if args.edit_file:
        new_text = Path(args.edit_file).read_text(encoding="utf-8")

    note = args.note or ""
    if args.interactive:
        return _interactive_review(pipeline, draft)
    if args.decision:
        return pipeline.apply_review(
            draft,
            ReviewStatus(args.decision),
            new_title=new_title,
            new_text=new_text,
            note=note,
        )
    if new_title is not None or new_text is not None:
        return pipeline.apply_review(
            draft,
            ReviewStatus.EDITED,
            new_title=new_title,
            new_text=new_text,
            note=note,
        )
    return draft


def _add_review_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--decision",
        choices=[s.value for s in ReviewStatus],
        help="Решение человека: draft, edited, approved или rejected.",
    )
    parser.add_argument("--title", help="Новый заголовок при ручной правке.")
    parser.add_argument("--text", help="Новый текст при ручной правке.")
    parser.add_argument("--edit-file", help="Путь к файлу с исправленным текстом поста.")
    parser.add_argument("--note", default="", help="Комментарий редактора.")
    parser.add_argument(
        "-i",
        "--interactive",
        action="store_true",
        help="Интерактивно просмотреть черновик и принять решение.",
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="content_draft_pipeline",
        description=(
            "content-draft-pipeline — конвейер генерации черновиков постов с шаблонами "
            "и обязательной проверкой человеком."
        ),
    )
    parser.add_argument(
        "--db",
        default=_default_db_path(),
        help="Путь к SQLite-базе черновиков (по умолчанию content_drafts.db).",
    )
    parser.add_argument(
        "--provider",
        default=_default_provider(),
        choices=["mock", "yandex"],
        help="Провайдер генерации и поиска изображений (по умолчанию mock).",
    )
    parser.add_argument(
        "--templates-dir",
        help="Необязательный путь к пользовательскому каталогу JSON-шаблонов.",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("templates", help="Показать доступные шаблоны постов.")

    create_parser = subparsers.add_parser(
        "create",
        help="Полный цикл: генерация черновика, ревью человеком и экспорт.",
    )
    create_parser.add_argument("--topic", required=True, help="Тема поста.")
    create_parser.add_argument(
        "--template",
        default="news",
        help="Идентификатор шаблона (news, breakdown, announcement, note).",
    )
    create_parser.add_argument("--audience", default="широкая аудитория", help="Целевая аудитория.")
    create_parser.add_argument("--notes", default="", help="Дополнительные факты/заметки.")
    create_parser.add_argument("--no-image", action="store_true", help="Не искать иллюстрацию.")
    _add_review_arguments(create_parser)
    create_parser.add_argument(
        "--format",
        choices=["md", "json"],
        default="md",
        help="Формат вывода/сохранения (md или json).",
    )
    create_parser.add_argument("--out", help="Сохранить результат в указанный файл.")

    gen_parser = subparsers.add_parser("generate", help="Сгенерировать черновик и сохранить в БД.")
    gen_parser.add_argument("--topic", required=True, help="Тема поста.")
    gen_parser.add_argument("--template", default="news", help="Идентификатор шаблона.")
    gen_parser.add_argument("--audience", default="широкая аудитория", help="Целевая аудитория.")
    gen_parser.add_argument("--notes", default="", help="Дополнительные факты/заметки.")
    gen_parser.add_argument("--no-image", action="store_true", help="Не искать иллюстрацию.")

    list_parser = subparsers.add_parser("list", help="Показать сохранённые черновики.")
    list_parser.add_argument(
        "--status",
        choices=[s.value for s in ReviewStatus],
        help="Фильтр по статусу ревью.",
    )

    show_parser = subparsers.add_parser("show", help="Показать черновик по ID.")
    show_parser.add_argument("id", type=int, help="Идентификатор черновика.")

    review_parser = subparsers.add_parser("review", help="Проверить/отредактировать черновик по ID.")
    review_parser.add_argument("id", type=int, help="Идентификатор черновика.")
    _add_review_arguments(review_parser)

    export_parser = subparsers.add_parser("export", help="Экспортировать черновик в Markdown или JSON.")
    export_parser.add_argument("id", type=int, help="Идентификатор черновика.")
    export_parser.add_argument("--format", choices=["md", "json"], default="md", help="Формат экспорта.")
    export_parser.add_argument("--out", help="Путь к выходному файлу (если не задан — stdout).")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        templates_dir = Path(args.templates_dir) if args.templates_dir else None
        registry = TemplateRegistry(directory=templates_dir)
        if args.command == "templates":
            for tpl in registry.list():
                print(f"{tpl.template_id:<14} {tpl.name} — {tpl.description}")
            return 0

        llm_provider, image_provider = build_providers(args.provider)
        with DraftStore(args.db) as store:
            pipeline = DraftPipeline(
                llm_provider=llm_provider,
                image_provider=image_provider,
                templates=registry,
                store=store,
            )

            if args.command == "generate":
                topic = Topic(title=args.topic, audience=args.audience, notes=args.notes)
                draft = pipeline.generate(
                    topic,
                    args.template,
                    image_limit=0 if args.no_image else 1,
                )
                _print_draft_preview(draft)
                return 0

            if args.command == "create":
                topic = Topic(title=args.topic, audience=args.audience, notes=args.notes)
                draft = pipeline.generate(
                    topic,
                    args.template,
                    image_limit=0 if args.no_image else 1,
                )
                draft = _apply_review_flags(pipeline, draft, args)
                if args.out:
                    saved = pipeline.export(draft, args.out, fmt=args.format)
                    print(f"Сохранено: {saved} (id={draft.id}, status={draft.status.value})")
                else:
                    print(pipeline.render(draft, fmt=args.format), end="")
                return 0

            if args.command == "list":
                status = ReviewStatus(args.status) if args.status else None
                drafts = store.list(status=status)
                if not drafts:
                    print("Черновиков пока нет.")
                    return 0
                for item in drafts:
                    print(
                        f"#{item.id:<4} [{item.status.value:<8}] "
                        f"({item.template_id}) {item.title}"
                    )
                return 0

            if args.command == "show":
                _print_draft_preview(store.get(args.id))
                return 0

            if args.command == "review":
                draft = store.get(args.id)
                draft = _apply_review_flags(pipeline, draft, args)
                _print_draft_preview(draft)
                return 0

            if args.command == "export":
                draft = store.get(args.id)
                if args.out:
                    saved = pipeline.export(draft, args.out, fmt=args.format)
                    print(f"Экспортировано: {saved}")
                else:
                    print(pipeline.render(draft, fmt=args.format), end="")
                return 0

    except (KeyError, ValueError, FileNotFoundError, ProviderError) as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
