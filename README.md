# content-draft-pipeline

Конвейер подготовки черновиков постов по шаблонам с обязательной проверкой человеком перед экспортом. Ядро работает на стандартной библиотеке Python 3.11+ без внешних зависимостей и API-ключей (через встроенный `MockProvider`).

## Возможности

- Четыре готовых JSON-шаблона: `news`, `breakdown`, `announcement`, `note`.
- Статусы ревью (`draft`, `edited`, `approved`, `rejected`) и локальное хранение в SQLite.
- CLI для полного цикла: генерация черновика, просмотр, правка, решение и экспорт в Markdown или JSON.
- Абстракции провайдеров (`LLMProvider`, `ImageSearchProvider`), встроенный офлайн `MockProvider` и опциональные адаптеры Yandex Cloud.
- Тонкий адаптер Telegram-меню для ручного ревью (без автопостинга и фонового спам-расписания).

## Структура

- `content_draft_pipeline/models.py`, `storage.py`, `pipeline.py` — модели, SQLite-хранилище и логика конвейера.
- `content_draft_pipeline/templates/` — JSON-шаблоны постов.
- `content_draft_pipeline/providers/` — базовые интерфейсы, `mock.py` и `yandex.py`.
- `content_draft_pipeline/cli.py`, `bot.py` — CLI и опциональный Telegram-адаптер.
- `tests/test_pipeline.py` — автотесты на `MockProvider`.

## Запуск и тесты

```bash
python3 -m content_draft_pipeline templates
python3 -m content_draft_pipeline create \
  --topic "Разбор архитектуры" \
  --template breakdown \
  --decision approved
python3 -m content_draft_pipeline list
python3 -m content_draft_pipeline export 1 --format json --out out/post.json
```

Тесты:

```bash
pytest -v
```

Переменные окружения (для работы не с mock-провайдером) описаны в `.env.example`. Для Telegram-адаптера нужно дополнительно поставить `pyTelegramBotAPI>=4.14`.

## Ограничения

Проект намеренно не публикует посты автоматически — только собирает и хранит черновики для ручного ревью. Сетевые провайдеры Yandex и Telegram long-polling в офлайн-прогоне не проверялись.
