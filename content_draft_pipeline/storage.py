"""Безопасное SQLite-хранилище черновиков content-draft-pipeline."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from content_draft_pipeline.models import Draft, ReviewStatus, utc_now_iso

_SCHEMA = """
CREATE TABLE IF NOT EXISTS drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    topic TEXT NOT NULL,
    template_id TEXT NOT NULL,
    title TEXT NOT NULL,
    text TEXT NOT NULL,
    image_query TEXT NOT NULL DEFAULT '',
    image_url TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft', 'edited', 'approved', 'rejected')),
    review_note TEXT NOT NULL DEFAULT '',
    provider TEXT NOT NULL DEFAULT 'mock',
    audience TEXT NOT NULL DEFAULT 'широкая аудитория',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    reviewed_at TEXT
)
"""


class DraftStore:
    """Хранилище черновиков на SQLite с параметризованными запросами."""

    def __init__(self, db_path: str | Path = "content_drafts.db") -> None:
        self.db_path = Path(db_path)
        if str(self.db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        self._conn.execute(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> DraftStore:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def add(self, draft: Draft) -> Draft:
        """Сохраняет новый черновик и возвращает копию с присвоенным ``id``."""
        now = utc_now_iso()
        cursor = self._conn.execute(
            """
            INSERT INTO drafts (
                topic, template_id, title, text, image_query, image_url,
                status, review_note, provider, audience,
                created_at, updated_at, reviewed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                draft.topic,
                draft.template_id,
                draft.title,
                draft.text,
                draft.image_query,
                draft.image_url,
                draft.status.value,
                draft.review_note,
                draft.provider,
                draft.audience,
                draft.created_at or now,
                draft.updated_at or now,
                draft.reviewed_at,
            ),
        )
        self._conn.commit()
        draft.id = int(cursor.lastrowid)
        return draft

    def get(self, draft_id: int) -> Draft:
        """Возвращает черновик по ``id`` или бросает ``KeyError``."""
        row = self._conn.execute(
            "SELECT * FROM drafts WHERE id = ?",
            (draft_id,),
        ).fetchone()
        if row is None:
            raise KeyError(f"Черновик #{draft_id} не найден.")
        return self._row_to_draft(row)

    def list(self, status: ReviewStatus | None = None) -> list[Draft]:
        """Возвращает черновики, отсортированные от новых к старым."""
        if status is not None:
            rows = self._conn.execute(
                "SELECT * FROM drafts WHERE status = ? ORDER BY id DESC",
                (status.value,),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM drafts ORDER BY id DESC"
            ).fetchall()
        return [self._row_to_draft(row) for row in rows]

    def update(self, draft: Draft) -> Draft:
        """Обновляет существующий черновик в хранилище."""
        if draft.id is None:
            raise ValueError("Невозможно обновить черновик без id.")
        draft.updated_at = utc_now_iso()
        cursor = self._conn.execute(
            """
            UPDATE drafts
               SET title = ?,
                   text = ?,
                   image_query = ?,
                   image_url = ?,
                   status = ?,
                   review_note = ?,
                   updated_at = ?,
                   reviewed_at = ?
             WHERE id = ?
            """,
            (
                draft.title,
                draft.text,
                draft.image_query,
                draft.image_url,
                draft.status.value,
                draft.review_note,
                draft.updated_at,
                draft.reviewed_at,
                draft.id,
            ),
        )
        self._conn.commit()
        if cursor.rowcount == 0:
            raise KeyError(f"Черновик #{draft.id} не найден.")
        return draft

    def delete(self, draft_id: int) -> None:
        """Удаляет черновик по ``id``."""
        cursor = self._conn.execute(
            "DELETE FROM drafts WHERE id = ?",
            (draft_id,),
        )
        self._conn.commit()
        if cursor.rowcount == 0:
            raise KeyError(f"Черновик #{draft_id} не найден.")

    @staticmethod
    def _row_to_draft(row: sqlite3.Row) -> Draft:
        return Draft(
            id=int(row["id"]),
            topic=str(row["topic"]),
            template_id=str(row["template_id"]),
            title=str(row["title"]),
            text=str(row["text"]),
            image_query=str(row["image_query"]),
            image_url=str(row["image_url"]),
            status=ReviewStatus(str(row["status"])),
            review_note=str(row["review_note"]),
            provider=str(row["provider"]),
            audience=str(row["audience"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
            reviewed_at=str(row["reviewed_at"]) if row["reviewed_at"] is not None else None,
        )
