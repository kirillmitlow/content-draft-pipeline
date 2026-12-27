"""Необязательные провайдеры Yandex Cloud на стандартной библиотеке Python.

Перенесены из ранних черновиков с заменой ``eval()`` на строгий разбор JSON
через ``json.loads`` и без сторонних HTTP-библиотек.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

from content_draft_pipeline.models import GeneratedContent, ImageCandidate, PostTemplate, Topic
from content_draft_pipeline.providers.base import (
    ImageSearchProvider,
    LLMProvider,
    ProviderError,
    extract_json_object,
)


class YandexLLMProvider(LLMProvider):
    """Генерация черновика через Yandex Foundation Models API."""

    name = "yandex"
    endpoint = "https://llm.api.cloud.yandex.net/foundationModels/v1/completion"

    def __init__(
        self,
        api_key: str | None = None,
        folder_id: str | None = None,
        model: str | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.api_key = api_key if api_key is not None else os.environ.get("YANDEX_API_KEY", "")
        self.folder_id = (
            folder_id if folder_id is not None else os.environ.get("YANDEX_FOLDER_ID", "")
        )
        self.model = model or os.environ.get("YANDEX_LLM_MODEL", "yandexgpt-lite")
        self.timeout = timeout

    def generate(self, template: PostTemplate, topic: Topic) -> GeneratedContent:
        if not self.api_key or not self.folder_id:
            raise ProviderError(
                "Для YandexLLMProvider задайте YANDEX_API_KEY и YANDEX_FOLDER_ID "
                "(или используйте --provider mock)."
            )

        prompts = template.build_prompts(topic)
        payload = {
            "modelUri": f"gpt://{self.folder_id}/{self.model}",
            "completionOptions": {
                "stream": False,
                "temperature": 0.5,
                "maxTokens": 1000,
            },
            "messages": [
                {"role": "system", "text": prompts["system"]},
                {"role": "user", "text": prompts["user"]},
            ],
        }
        request = urllib.request.Request(
            self.endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Api-Key {self.api_key}",
                "x-folder-id": self.folder_id,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, json.JSONDecodeError) as exc:
            raise ProviderError(f"Ошибка вызова Yandex LLM API: {exc}") from exc

        try:
            raw_text = data["result"]["alternatives"][0]["message"]["text"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"Неожиданный формат ответа Yandex LLM API: {exc}") from exc

        parsed = extract_json_object(str(raw_text))
        title = parsed.get("title", topic.title).strip()
        text = parsed.get("text", "").strip()
        if not text:
            raise ProviderError("Модель вернула пустое поле text.")
        return GeneratedContent(
            title=title or topic.title,
            text=text,
            image_query=parsed.get("image_query", topic.title).strip(),
            raw_provider=self.name,
        )


class YandexImageProvider(ImageSearchProvider):
    """Поиск изображений через Yandex Search API (v2)."""

    name = "yandex"
    endpoint = "https://searchapi.api.cloud.yandex.net/v2/image/search"

    def __init__(
        self,
        api_key: str | None = None,
        folder_id: str | None = None,
        timeout: float = 20.0,
    ) -> None:
        self.api_key = api_key if api_key is not None else os.environ.get("YANDEX_API_KEY", "")
        self.folder_id = (
            folder_id if folder_id is not None else os.environ.get("YANDEX_FOLDER_ID", "")
        )
        self.timeout = timeout

    def search(self, query: str, limit: int = 3) -> list[ImageCandidate]:
        if not self.api_key or not self.folder_id:
            raise ProviderError(
                "Для YandexImageProvider задайте YANDEX_API_KEY и YANDEX_FOLDER_ID "
                "(или используйте --provider mock)."
            )

        payload = {
            "query": {"searchType": "SEARCH_TYPE_RU", "queryText": query},
            "folderId": self.folder_id,
            "docsOnPage": max(1, min(limit, 10)),
        }
        request = urllib.request.Request(
            self.endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Api-Key {self.api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
            xml_str = base64.b64decode(data["rawData"]).decode("utf-8")
            root = ET.fromstring(xml_str)
        except (urllib.error.URLError, KeyError, ValueError, ET.ParseError) as exc:
            raise ProviderError(f"Ошибка вызова Yandex Image Search API: {exc}") from exc

        results: list[ImageCandidate] = []
        for doc in root.findall(".//doc"):
            url_elem = doc.find("url")
            if url_elem is not None and url_elem.text:
                results.append(
                    ImageCandidate(
                        url=url_elem.text.strip(),
                        alt=query,
                        source=self.name,
                    )
                )
            if len(results) >= limit:
                break
        return results
