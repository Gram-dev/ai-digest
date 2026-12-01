"""Хранение выпусков: один JSON-файл на день в data/issues/."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def issue_path(data_dir: Path, date: str) -> Path:
    return data_dir / f"{date}.json"


def load_all(data_dir: Path) -> list[dict[str, Any]]:
    """Все выпуски, новые первыми."""
    issues = []
    for p in sorted(data_dir.glob("*.json"), reverse=True):
        try:
            issues.append(json.loads(p.read_text(encoding="utf-8")))
        except json.JSONDecodeError:
            continue
    issues.sort(key=lambda i: i.get("date", ""), reverse=True)
    return issues


def save(data_dir: Path, issue: dict[str, Any]) -> Path:
    data_dir.mkdir(parents=True, exist_ok=True)
    path = issue_path(data_dir, issue["date"])
    path.write_text(json.dumps(issue, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def next_number(issues: list[dict[str, Any]], start: int, date: str) -> int:
    for i in issues:  # перезапуск того же дня сохраняет номер
        if i.get("date") == date:
            return int(i["number"])
    numbers = [int(i.get("number", 0)) for i in issues if i.get("date", "") < date]
    return max(numbers) + 1 if numbers else start


def recent_headlines(issues: list[dict[str, Any]], before: str, days: int = 4) -> list[str]:
    out = []
    for issue in [i for i in issues if i.get("date", "") < before][:days]:
        out += [n["title"] for n in issue.get("news", [])]
    return out


def recent_urls(issues: list[dict[str, Any]], before: str, days: int = 7) -> set[str]:
    urls = set()
    for issue in [i for i in issues if i.get("date", "") < before][:days]:
        for n in issue.get("news", []) + issue.get("guides", []):
            urls.add(n.get("primary_url", ""))
    urls.discard("")
    return urls


def drop_repeats(digest: dict[str, Any], seen: set[str]) -> list[str]:
    """Убирает новости, первоисточник которых уже был в недавних выпусках. Возвращает их заголовки."""
    removed: list[str] = []
    for key in ("news", "guides"):
        kept = []
        for n in digest[key]:
            if n["primary_url"] in seen:
                removed.append(n["title"])
            else:
                kept.append(n)
        digest[key] = kept
    return removed
