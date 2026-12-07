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


AI_KEYS = ("news", "guides")
SOC_KEYS = ("incidents", "vulnerabilities", "tools", "career")


def _needs_x_widget(issue: dict[str, Any], keys: tuple[str, ...] = AI_KEYS) -> bool:
    for key in keys:
        for it in issue.get(key) or []:
            video = (it.get("media") or {}).get("video")
            if video and video.get("kind") == "x":
                return True
    return False


def _ai_links(root: str) -> list[dict[str, Any]]:
    return [
        {"label": "AI", "href": f"{root}index.html", "active": True},
        {"label": "SOC", "href": f"{root}soc/index.html"},
        {"label": "Архив", "href": f"{root}index.html#archive"},
        {"label": "RSS", "href": f"{root}feed.xml"},
    ]


def _soc_links(root: str) -> list[dict[str, Any]]:
    return [
        {"label": "AI", "href": f"{root}../index.html"},
        {"label": "SOC", "href": f"{root}index.html", "active": True},
        {"label": "База знаний", "href": f"{root}knowledge.html"},
        {"label": "Архив", "href": f"{root}index.html#archive"},
        {"label": "RSS", "href": f"{root}feed.xml"},
    ]


def _prepare(out: Path, clean: bool) -> None:
    if clean and out.exists():
        shutil.rmtree(out)
    (out / "issues").mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "static" / "style.css", out / "style.css")
    shutil.copy(ROOT / "static" / "app.js", out / "app.js")


def _feed(env: Environment, out: Path, issues: list[dict[str, Any]], keys: tuple[str, ...], site_url: str, **common: Any) -> None:
    feed_items = []
    for issue in issues[:30]:
        dt = datetime.fromisoformat(issue["generated_at"])
        heads = [n["title"] for key in keys for n in issue.get(key) or []]
        feed_items.append({**issue, "rfc822": format_datetime(dt), "headlines": heads})
    feed = env.get_template("feed.xml").render(items=feed_items, site_url=site_url, **common)
    (out / "feed.xml").write_text(feed, encoding="utf-8")


def _pager(issues: list[dict[str, Any]], idx: int) -> dict[str, Any]:
    return {"newer": issues[idx - 1] if idx > 0 else None, "older": issues[idx + 1] if idx + 1 < len(issues) else None}


def build_site(issues: list[dict[str, Any]], settings: Settings) -> Path:
    """Пересобирает AI-дайджест в корне сайта (папка site/ очищается)."""
    out = settings.site_dir
    _prepare(out, clean=True)
    (out / ".nojekyll").write_text("")

    env = _env()
    common = {"site_title": settings.site_title, "site_url": settings.site_url, "issues": issues}

    page = env.get_template("issue.html")
    for idx, issue in enumerate(issues):
        html = page.render(
            issue=issue, nav=_pager(issues, idx), root="../", top_links=_ai_links("../"), x_widget=_needs_x_widget(issue), **common
        )
        (out / "issues" / f"{issue['date']}.html").write_text(html, encoding="utf-8")

    latest = issues[0] if issues else None
    index = env.get_template("index.html").render(
        issue=latest,
        nav={"newer": None, "older": issues[1] if len(issues) > 1 else None},
        root="",
        top_links=_ai_links(""),
        x_widget=bool(latest and _needs_x_widget(latest)),
        **common,
    )
    (out / "index.html").write_text(index, encoding="utf-8")
    _feed(env, out, issues, AI_KEYS, settings.site_url, site_title=settings.site_title)
    return out


def knowledge(issues: list[dict[str, Any]]) -> dict[str, Any]:
    """База знаний: все разборы и термины из всех выпусков (термины — без повторов, по алфавиту)."""
    dives, terms = [], {}
    for issue in sorted(issues, key=lambda i: i["date"]):
        ref = {"date": issue["date"], "number": issue["number"]}
        dd = issue.get("deep_dive")
        if dd and dd.get("title"):
            dives.append({**dd, **ref})
        for t in issue.get("terms") or []:
            key = t["term"].casefold()
            if key not in terms:
                terms[key] = {**t, **ref}
    dives.reverse()
    groups: dict[str, list[dict[str, Any]]] = {}
    for d in dives:
        groups.setdefault((d.get("tags") or ["Разное"])[0], []).append(d)
    return {
        "dives": dives,
        "dive_groups": sorted(groups.items(), key=lambda kv: kv[0].casefold()),
        "terms": sorted(terms.values(), key=lambda t: t["term"].casefold()),
    }


def build_soc_site(issues: list[dict[str, Any]], settings: Settings) -> Path:
    """SOC-дайджест в подпапке site/soc/: выпуски, архив, база знаний, RSS."""
    out = settings.site_dir / "soc"
    _prepare(out, clean=True)
    env = _env()
    site_url = f"{settings.site_url}soc/" if settings.site_url else ""
    common = {"site_title": settings.soc_title, "site_url": site_url, "issues": issues}

    page = env.get_template("soc/issue.html")
    for idx, issue in enumerate(issues):
        html = page.render(
            issue=issue, nav=_pager(issues, idx), root="../", top_links=_soc_links("../"),
            x_widget=_needs_x_widget(issue, SOC_KEYS), **common,
        )
        (out / "issues" / f"{issue['date']}.html").write_text(html, encoding="utf-8")

    latest = issues[0] if issues else None
    index = env.get_template("soc/index.html").render(
        issue=latest,
        nav={"newer": None, "older": issues[1] if len(issues) > 1 else None},
        root="",
        top_links=_soc_links(""),
        x_widget=bool(latest and _needs_x_widget(latest, SOC_KEYS)),
        **common,
    )
    (out / "index.html").write_text(index, encoding="utf-8")

    kb = env.get_template("soc/knowledge.html").render(kb=knowledge(issues), root="", top_links=_soc_links(""), **common)
    (out / "knowledge.html").write_text(kb, encoding="utf-8")
    _feed(env, out, issues, SOC_KEYS, site_url, site_title=settings.soc_title)
    return out


RESERVED = {"issues", "soc", "style.css", "app.js", "feed.xml", "index.html", ".nojekyll"}


def copy_pages(settings: Settings, src: Path | None = None) -> list[str]:
    """Отдельные страницы из папки pages/ (например, pages/gargantua/index.html → /gargantua/) копируются в сайт как есть."""
    src = src or ROOT / "pages"
    if not src.is_dir():
        return []
    copied = []
    for item in sorted(src.iterdir()):
        if item.name.startswith(".") or item.name in RESERVED:
            continue
        dest = settings.site_dir / item.name
        if item.is_dir():
            shutil.copytree(item, dest, dirs_exist_ok=True)
        else:
            shutil.copy(item, dest)
        copied.append(item.name)
    return copied
