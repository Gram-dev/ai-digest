"""Структура выпуска: схема инструмента publish_digest и проверка того, что вернула модель."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

_SOURCE = {
    "type": "object",
    "properties": {
        "name": {"type": "string", "description": "Короткое имя источника: «Anthropic», «Reuters», «arXiv», «GitHub»"},
        "url": {"type": "string"},
    },
    "required": ["name", "url"],
}

_ITEM_PROPS = {
    "title": {"type": "string", "description": "Заголовок — суть одной фразой"},
    "body": {
        "type": "string",
        "description": "Текст: абзацы через пустую строку, пункты списка начинаются с «- »",
    },
    "primary_url": {
        "type": "string",
        "description": "Первоисточник (блог/анонс компании, статья, репозиторий, документ). Из него берутся картинка и видео.",
    },
    "sources": {"type": "array", "items": _SOURCE, "description": "Все использованные источники, первоисточник первым"},
    "video_urls": {
        "type": "array",
        "items": {"type": "string"},
        "description": "Официальные видео по теме: YouTube, пост в X с роликом, прямая ссылка на mp4",
    },
    "about_person": {"type": "boolean", "description": "Сюжет прежде всего о конкретном человеке"},
    "image_url": {"type": "string", "description": "Картинка первоисточника (og:image), если известна; не фото людей"},
}

PUBLISH_TOOL: dict[str, Any] = {
    "name": "publish_digest",
    "description": "Опубликовать готовый выпуск дайджеста. Вызывается один раз, когда весь материал собран и проверен.",
    "input_schema": {
        "type": "object",
        "properties": {
            "lead": {"type": "string", "description": "1–2 предложения: главное за сутки"},
            "opinions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "author": {"type": "string"},
                        "context": {"type": "string", "description": "Кто это и по какому поводу высказывание"},
                        "quote": {"type": "string", "description": "Перевод на русский, 1–3 предложения"},
                        "url": {"type": "string", "description": "Ссылка на оригинальный пост"},
                    },
                    "required": ["author", "context", "quote", "url"],
                },
            },
            "news": {
                "type": "array",
                "items": {"type": "object", "properties": _ITEM_PROPS, "required": ["title", "body", "primary_url", "sources"]},
            },
            "guides": {
                "type": "array",
                "items": {"type": "object", "properties": _ITEM_PROPS, "required": ["title", "body", "primary_url", "sources"]},
            },
        },
        "required": ["lead", "opinions", "news", "guides"],
    },
}


class DigestError(ValueError):
    """Модель вернула выпуск, который нельзя опубликовать."""


def _is_url(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    p = urlparse(value.strip())
    return p.scheme in ("http", "https") and bool(p.netloc)


def _clean_str(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _clean_item(raw: dict[str, Any]) -> dict[str, Any] | None:
    title, body = _clean_str(raw.get("title")), _clean_str(raw.get("body"))
    if not title or not body:
        return None
    sources = []
    seen = set()
    for s in raw.get("sources") or []:
        if isinstance(s, dict) and _is_url(s.get("url")) and s["url"] not in seen:
            seen.add(s["url"])
            sources.append({"name": _clean_str(s.get("name")) or urlparse(s["url"]).netloc, "url": s["url"].strip()})
    primary = _clean_str(raw.get("primary_url"))
    if not _is_url(primary):
        primary = sources[0]["url"] if sources else ""
    if primary and primary not in seen:
        sources.insert(0, {"name": urlparse(primary).netloc.removeprefix("www."), "url": primary})
    if not sources:
        return None
    videos = [v.strip() for v in raw.get("video_urls") or [] if _is_url(v)]
    item = {
        "title": title,
        "body": body,
        "primary_url": primary,
        "sources": sources,
        "video_urls": videos,
        "about_person": bool(raw.get("about_person")),
    }
    if _is_url(raw.get("image_url")):
        item["image_url"] = raw["image_url"].strip()
    return item


def normalize(raw: dict[str, Any]) -> dict[str, Any]:
    """Чистит выпуск от модели. Бросает DigestError с понятным текстом, если публиковать нечего."""
    if not isinstance(raw, dict):
        raise DigestError("Ожидался объект с полями lead, opinions, news, guides.")

    opinions = []
    for o in raw.get("opinions") or []:
        if not isinstance(o, dict):
            continue
        author, quote, url = _clean_str(o.get("author")), _clean_str(o.get("quote")), _clean_str(o.get("url"))
        if author and quote and _is_url(url):
            opinions.append({"author": author, "context": _clean_str(o.get("context")), "quote": quote, "url": url})

    news = [i for i in (_clean_item(x) for x in raw.get("news") or [] if isinstance(x, dict)) if i]
    guides = [i for i in (_clean_item(x) for x in raw.get("guides") or [] if isinstance(x, dict)) if i]

    if len(news) < 3:
        raise DigestError(
            f"В разделе news только {len(news)} годных новостей (нужно хотя бы 3, у каждой title, body и рабочая ссылка в sources). "
            "Дополни выпуск и вызови publish_digest ещё раз."
        )
    return {"lead": _clean_str(raw.get("lead")), "opinions": opinions, "news": news, "guides": guides}
