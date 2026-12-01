"""Этап 3: статический сайт — главная (свежий выпуск + архив), страница каждого выпуска, RSS."""

from __future__ import annotations

import re
import shutil
from datetime import datetime
from email.utils import format_datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup, escape

from .config import ROOT, Settings

MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"]
WEEKDAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]

_BOLD = re.compile(r"\*\*(.+?)\*\*")


def _inline(text: str) -> Markup:
    """Экранирует текст и превращает **жирный** в <b>."""
    return Markup(_BOLD.sub(r"<b>\1</b>", str(escape(text))))


def rich(text: str) -> Markup:
    """Абзацы через пустую строку, пункты списка — строки с «- » или «• »."""
    out: list[str] = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        para: list[str] = []
        items: list[str] = []

        def flush_para() -> None:
            if para:
                out.append(f"<p>{_inline(' '.join(para))}</p>")
                para.clear()

        def flush_list() -> None:
            if items:
                out.append("<ul>" + "".join(f"<li>{_inline(i)}</li>" for i in items) + "</ul>")
                items.clear()

        for ln in lines:
            m = re.match(r"^[-•*]\s+(.*)", ln)
            if m:
                flush_para()
                items.append(m.group(1))
            else:
                flush_list()
                para.append(ln)
        flush_para()
        flush_list()
    return Markup("\n".join(out))


def human_date(iso: str) -> str:
    d = datetime.fromisoformat(iso)
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}, {WEEKDAYS[d.weekday()]}"


def short_date(iso: str) -> str:
    d = datetime.fromisoformat(iso)
    return f"{d.day} {MONTHS[d.month - 1]}"


def domain(url: str) -> str:
    return (urlparse(url).hostname or "").removeprefix("www.")


def link_label(url: str) -> str:
    host = domain(url)
    if host in ("x.com", "twitter.com"):
        return "твит"
    if host in ("threads.net", "bsky.app", "linkedin.com", "mastodon.social"):
        return "пост"
    if "substack" in host or "blog" in host or "medium.com" in host:
        return "блог"
    return host or "источник"


def _env() -> Environment:
    env = Environment(
        loader=FileSystemLoader(ROOT / "templates"),
        autoescape=select_autoescape(["html", "xml"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters.update(rich=rich, human_date=human_date, short_date=short_date, domain=domain, link_label=link_label)
    return env


def _needs_x_widget(issue: dict[str, Any]) -> bool:
    return any((it.get("media") or {}).get("video", {}) and it["media"]["video"]["kind"] == "x" for it in issue["news"] + issue["guides"])


def build_site(issues: list[dict[str, Any]], settings: Settings) -> Path:
    """Пересобирает весь сайт из списка выпусков (новые первыми)."""
    out = settings.site_dir
    if out.exists():
        shutil.rmtree(out)
    (out / "issues").mkdir(parents=True)
    shutil.copy(ROOT / "static" / "style.css", out / "style.css")
    shutil.copy(ROOT / "static" / "app.js", out / "app.js")
    (out / ".nojekyll").write_text("")

    env = _env()
    common = {"site_title": settings.site_title, "site_url": settings.site_url, "issues": issues}

    page = env.get_template("issue.html")
    for idx, issue in enumerate(issues):
        nav = {
            "newer": issues[idx - 1] if idx > 0 else None,
            "older": issues[idx + 1] if idx + 1 < len(issues) else None,
        }
        html = page.render(issue=issue, nav=nav, root="../", x_widget=_needs_x_widget(issue), **common)
        (out / "issues" / f"{issue['date']}.html").write_text(html, encoding="utf-8")

    latest = issues[0] if issues else None
    index = env.get_template("index.html").render(
        issue=latest,
        nav={"newer": None, "older": issues[1] if len(issues) > 1 else None},
        root="",
        x_widget=bool(latest and _needs_x_widget(latest)),
        **common,
    )
    (out / "index.html").write_text(index, encoding="utf-8")

    feed_items = []
    for issue in issues[:30]:
        dt = datetime.fromisoformat(issue["generated_at"])
        feed_items.append({**issue, "rfc822": format_datetime(dt)})
    feed = env.get_template("feed.xml").render(items=feed_items, **common)
    (out / "feed.xml").write_text(feed, encoding="utf-8")
    return out
