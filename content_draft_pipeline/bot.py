"""Тонкий адаптер Telegram-меню для выбора шаблона и ручного ревью черновика.

Адаптер намеренно НЕ содержит автопостинга по расписанию, фоновых циклов
генерации и рекурсивной пересылки сообщений.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Protocol

from content_draft_pipeline.models import Draft, ReviewStatus, Topic
from content_draft_pipeline.pipeline import DraftPipeline


class BotClient(Protocol):
    """Минимальный интерфейс клиента Telegram для тестируемости без сети."""

    def send_message(self, chat_id: int, text: str, reply_markup: object | None = None) -> None: ...


@dataclass(frozen=True)
class MenuButton:
    """Описание кнопки inline-меню (не зависит от сторонней библиотеки)."""

    text: str
    callback_data: str


class ReviewBotAdapter:
    """Управляет диалогом: выбор шаблона → ввод темы → одобрение/отклонение черновика."""

    def __init__(
        self,
        pipeline: DraftPipeline,
        admin_id: int,
        client: BotClient | None = None,
    ) -> None:
        self.pipeline = pipeline
        self.admin_id = admin_id
        self.client = client
        self._selected_template: dict[int, str] = {}
        self._active_draft_id: dict[int, int] = {}

    def is_authorized(self, user_id: int) -> bool:
        return user_id == self.admin_id

    def template_menu(self) -> list[MenuButton]:
        """Возвращает кнопки выбора шаблона поста."""
        return [
            MenuButton(
                text=tpl.name,
                callback_data=f"tpl:{tpl.template_id}",
            )
            for tpl in self.pipeline.templates.list()
        ]

    def review_menu(self, draft_id: int) -> list[MenuButton]:
        """Возвращает кнопки явного решения человека по черновику."""
        return [
            MenuButton(text="Одобрить", callback_data=f"review:{draft_id}:approved"),
            MenuButton(text="Отклонить", callback_data=f"review:{draft_id}:rejected"),
            MenuButton(text="Оставить черновиком", callback_data=f"review:{draft_id}:draft"),
        ]

    def handle_command(self, user_id: int, command: str) -> str:
        if not self.is_authorized(user_id):
            return "Доступ разрешён только администратору."
        if command.strip() in ("/start", "/new"):
            return "Выберите шаблон для нового черновика:"
        return "Доступные команды: /start, /new."

    def handle_callback(self, user_id: int, callback_data: str) -> tuple[str, list[MenuButton]]:
        """Обрабатывает нажатие кнопки меню без side-effect публикаций."""
        if not self.is_authorized(user_id):
            return "Доступ разрешён только администратору.", []

        if callback_data.startswith("tpl:"):
            template_id = callback_data.split(":", 1)[1]
            template = self.pipeline.templates.get(template_id)
            self._selected_template[user_id] = template.template_id
            return f"Шаблон «{template.name}» выбран. Отправьте тему поста.", []

        if callback_data.startswith("review:"):
            _, raw_id, raw_status = callback_data.split(":", 2)
            draft_id = int(raw_id)
            status = ReviewStatus(raw_status)
            if self.pipeline.store is None:
                raise RuntimeError("Для ревью через бота требуется подключённое хранилище.")
            draft = self.pipeline.store.get(draft_id)
            self.pipeline.apply_review(draft, status)
            return f"Черновик #{draft_id} переведён в статус: {status.value}.", []

        return "Неизвестное действие меню.", self.template_menu()

    def handle_topic_text(self, user_id: int, text: str) -> tuple[Draft, list[MenuButton]]:
        """Принимает тему после выбора шаблона и возвращает черновик на проверку."""
        if not self.is_authorized(user_id):
            raise PermissionError("Доступ разрешён только администратору.")
        template_id = self._selected_template.get(user_id)
        if not template_id:
            raise ValueError("Сначала выберите шаблон в меню (/start).")
        draft = self.pipeline.generate(Topic(title=text), template_id)
        if draft.id is not None:
            self._active_draft_id[user_id] = draft.id
            buttons = self.review_menu(draft.id)
        else:
            buttons = []
        return draft, buttons


def run_telegram_polling(pipeline: DraftPipeline) -> None:
    """Запускает Telegram long-polling при установленном ``pyTelegramBotAPI``.

    Требует переменные окружения ``TELEGRAM_BOT_TOKEN`` и ``TELEGRAM_ADMIN_ID``.
    """
    try:
        import telebot
        from telebot import types
    except ImportError as exc:
        raise RuntimeError(
            "Для запуска Telegram-адаптера установите опциональную зависимость: "
            "pip install 'pyTelegramBotAPI>=4.14'"
        ) from exc

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    admin_raw = os.environ.get("TELEGRAM_ADMIN_ID", "").strip()
    if not token or not admin_raw.isdigit() or int(admin_raw) == 0:
        raise RuntimeError("Задайте TELEGRAM_BOT_TOKEN и положительный TELEGRAM_ADMIN_ID.")

    admin_id = int(admin_raw)
    bot = telebot.TeleBot(token)
    adapter = ReviewBotAdapter(pipeline=pipeline, admin_id=admin_id, client=bot)

    def _to_markup(buttons: list[MenuButton]) -> types.InlineKeyboardMarkup | None:
        if not buttons:
            return None
        markup = types.InlineKeyboardMarkup()
        for btn in buttons:
            markup.add(types.InlineKeyboardButton(text=btn.text, callback_data=btn.callback_data))
        return markup

    @bot.message_handler(commands=["start", "new"])
    def _on_start(message: types.Message) -> None:
        reply = adapter.handle_command(message.from_user.id, message.text or "/start")
        bot.send_message(
            message.chat.id,
            reply,
            reply_markup=_to_markup(adapter.template_menu()),
        )

    @bot.callback_query_handler(func=lambda call: True)
    def _on_callback(call: types.CallbackQuery) -> None:
        reply, buttons = adapter.handle_callback(call.from_user.id, call.data or "")
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, reply, reply_markup=_to_markup(buttons))

    @bot.message_handler(func=lambda message: True)
    def _on_text(message: types.Message) -> None:
        try:
            draft, buttons = adapter.handle_topic_text(message.from_user.id, message.text or "")
        except (PermissionError, ValueError) as exc:
            bot.send_message(message.chat.id, str(exc))
            return
        bot.send_message(
            message.chat.id,
            draft.to_markdown(),
            reply_markup=_to_markup(buttons),
        )

    bot.polling(none_stop=True)
