"""Необязательно: анонс выпуска в Telegram-канал. Только стандартная библиотека."""

from __future__ import annotations

import html
import json
import logging
import urllib.request
from typing import Any

log = logging.getLogger(__name__)
LIMIT = 4000  # у Telegram 4096 символов на сообщение


def build_message(issue: dict[str, Any], site_title: str, site_url: str) -> str:
    head = f"<b>{html.escape(site_title)} #{issue['number']}</b>"
    parts = [head]
    if issue.get("lead"):
        parts.append(html.escape(issue["lead"]))
    link = f"{site_url}issues/{issue['date']}.html" if site_url else ""
    tail = f'\n<a href="{html.escape(link)}">Читать выпуск полностью →</a>' if link else ""
    lines = []
    for n in issue["news"]:
        line = f'• <a href="{html.escape(n["primary_url"])}">{html.escape(n["title"])}</a>'
        if len("\n\n".join(parts + ["\n".join(lines + [line])])) + len(tail) > LIMIT:
            break
        lines.append(line)
    parts.append("\n".join(lines))
    return "\n\n".join(parts) + tail


def send(issue: dict[str, Any], token: str, chat_id: str, site_title: str, site_url: str) -> bool:
    preview: dict[str, Any] = (
        {"url": f"{site_url}issues/{issue['date']}.html", "prefer_large_media": True} if site_url else {"is_disabled": True}
    )
    payload = {
        "chat_id": chat_id,
        "text": build_message(issue, site_title, site_url),
        "parse_mode": "HTML",
        "link_preview_options": preview,
    }
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            ok = json.loads(r.read()).get("ok", False)
    except Exception as err:  # анонс не должен ронять публикацию
        log.error("Telegram: %s", err)
        return False
    log.info("Telegram: %s", "отправлено" if ok else "ошибка")
    return bool(ok)
