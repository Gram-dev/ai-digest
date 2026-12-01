"""Этап 1: Claude ищет новости в интернете и возвращает выпуск через инструмент publish_digest."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from .config import Settings
from .schema import PUBLISH_TOOL, DigestError, normalize

log = logging.getLogger(__name__)

MAX_ROUNDS = 8  # сколько раз продолжать разговор (pause_turn, исправления), прежде чем сдаться

# Цены за 1 млн токенов (вход, выход) — только для оценки стоимости в логе.
PRICES = {
    "claude-fable-5-2": (8.0, 40.0),
    "claude-opus-5-5": (4.0, 20.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-haiku-5-5": (0.10, 0.50),
}
SEARCH_PRICE = 0.01  # $10 за 1000 поисков


def build_prompt(settings: Settings, now: datetime, recent: list[str]) -> str:
    template = settings.prompt_path.read_text(encoding="utf-8")
    since = now - timedelta(hours=settings.window_hours)
    fmt = "%d.%m.%Y %H:%M"
    recent_text = "\n".join(f"- {t}" for t in recent) if recent else "- (это первый выпуск)"
    return (
        template.replace("{{NOW}}", now.strftime(fmt))
        .replace("{{SINCE}}", since.strftime(fmt))
        .replace("{{TZ}}", settings.timezone)
        .replace("{{RECENT}}", recent_text)
    )


def _search_tool(settings: Settings) -> dict[str, Any]:
    tool: dict[str, Any] = {"type": settings.search_tool, "name": "web_search", "max_uses": settings.max_searches}
    return tool


def _call(client: Any, **kwargs: Any) -> Any:
    """Один запрос к API. Стриминг нужен, чтобы длинные ходы с поиском не упирались в таймауты."""
    with client.messages.stream(**kwargs) as stream:
        return stream.get_final_message()


class Usage:
    def __init__(self) -> None:
        self.input_tokens = 0
        self.output_tokens = 0
        self.cache_read = 0
        self.searches = 0

    def add(self, usage: Any) -> None:
        if usage is None:
            return
        self.input_tokens += getattr(usage, "input_tokens", 0) or 0
        self.output_tokens += getattr(usage, "output_tokens", 0) or 0
        self.cache_read += getattr(usage, "cache_read_input_tokens", 0) or 0
        stu = getattr(usage, "server_tool_use", None)
        self.searches += (getattr(stu, "web_search_requests", 0) or 0) if stu else 0

    def cost(self, model: str) -> float | None:
        if model not in PRICES:
            return None
        pin, pout = PRICES[model]
        return round(
            (self.input_tokens + self.cache_read * 0.1) * pin / 1e6 + self.output_tokens * pout / 1e6 + self.searches * SEARCH_PRICE,
            3,
        )

    def as_dict(self, model: str) -> dict[str, Any]:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cache_read_tokens": self.cache_read,
            "web_searches": self.searches,
            "estimated_cost_usd": self.cost(model),
        }


def collect(settings: Settings, now: datetime, recent: list[str], client: Any = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Возвращает (выпуск, статистика расхода)."""
    if client is None:
        import anthropic

        client = anthropic.Anthropic(max_retries=4, timeout=900)

    system = build_prompt(settings, now, recent)
    messages: list[dict[str, Any]] = [
        {
            "role": "user",
            "content": f"Собери выпуск AI-дайджеста за {now.strftime('%d.%m.%Y')}. Ищи, проверяй первоисточники, затем вызови publish_digest.",
        }
    ]
    tools = [_search_tool(settings), PUBLISH_TOOL]
    usage = Usage()

    for round_no in range(1, MAX_ROUNDS + 1):
        log.info("Запрос к %s, раунд %d", settings.model, round_no)
        resp = _call(
            client,
            model=settings.model,
            max_tokens=settings.max_tokens,
            system=system,
            tools=tools,
            messages=messages,
        )
        usage.add(getattr(resp, "usage", None))
        content = list(resp.content)
        messages.append({"role": "assistant", "content": content})

        calls = [b for b in content if getattr(b, "type", None) == "tool_use"]
        publish = next((b for b in calls if b.name == "publish_digest"), None)

        if publish is not None:
            try:
                digest = normalize(publish.input)
            except DigestError as err:
                log.warning("Выпуск не прошёл проверку: %s", err)
                messages.append(
                    {
                        "role": "user",
                        "content": [
                            {"type": "tool_result", "tool_use_id": publish.id, "is_error": True, "content": str(err)}
                        ]
                        + [
                            {"type": "tool_result", "tool_use_id": c.id, "is_error": True, "content": "Неизвестный инструмент."}
                            for c in calls
                            if c is not publish
                        ],
                    }
                )
                continue
            stats = usage.as_dict(settings.model)
            log.info("Выпуск получен: %d новостей, расход %s", len(digest["news"]), stats)
            return digest, stats

        if resp.stop_reason == "pause_turn":
            # Сервер прервал длинный ход с поиском — продолжаем тот же ход.
            continue

        if calls:
            # Модель вызвала незнакомый клиентский инструмент — сообщаем об ошибке.
            messages.append(
                {
                    "role": "user",
                    "content": [
                        {"type": "tool_result", "tool_use_id": c.id, "is_error": True, "content": "Такого инструмента нет. Используй web_search и publish_digest."}
                        for c in calls
                    ],
                }
            )
            continue

        # end_turn или max_tokens без публикации
        messages.append(
            {
                "role": "user",
                "content": "Материала достаточно. Теперь вызови publish_digest с готовым выпуском — одним вызовом, без лишнего текста.",
            }
        )

    raise RuntimeError(f"Модель не опубликовала выпуск за {MAX_ROUNDS} раундов. Расход: {usage.as_dict(settings.model)}")
