"""Командная строка.

Основной режим — без API: выпуск пишет Claude (задача по расписанию), GitHub собирает сайт.

    python -m digest recent             прошлые выпуски: что уже было, какой номер следующий
    python -m digest add draft.json     проверить черновик выпуска и сохранить в data/issues
    python -m digest enrich             найти картинки и видео для новых выпусков (на GitHub)
    python -m digest build              собрать сайт в папку site/
    python -m digest media URL          показать, какие картинку и видео найдёт приложение на странице
    python -m digest notify             анонс последнего выпуска в Telegram

Режим с API (нужен ключ ANTHROPIC_API_KEY и pip install -r requirements-api.txt):

    python -m digest run                собрать выпуск через Claude API и пересобрать сайт
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import storage
from .config import load_settings

log = logging.getLogger("digest")


def _now(tz: str) -> datetime:
    return datetime.now(ZoneInfo(tz)).replace(microsecond=0)


# ---------- режим без API ----------

def cmd_recent(args: argparse.Namespace) -> int:
    s = load_settings()
    now = _now(s.timezone)
    today = now.date().isoformat()
    issues = storage.load_all(s.data_dir)
    print(f"Сейчас: {now.strftime('%d.%m.%Y %H:%M')} ({s.timezone}). Дата выпуска: {today}.")
    print(f"Выпуск за сегодня уже есть: {'да' if storage.issue_path(s.data_dir, today).exists() else 'нет'}.")
    print(f"Номер выпуска за сегодня: {storage.next_number(issues, s.start_number, today)}.")
    recent = [i for i in issues if i.get("date", "") < today][: args.days]
    if not recent:
        print("Прошлых выпусков нет — это первый.")
        return 0
    print(f"\nУже было в последних {len(recent)} выпусках (не повторять без существенного развития):")
    for issue in recent:
        print(f"\n#{issue['number']} — {issue['date']}")
        for n in issue.get("news", []) + issue.get("guides", []):
            print(f"  - {n['title']}  <{n['primary_url']}>")
    return 0


def cmd_add(args: argparse.Namespace) -> int:
    from .schema import DigestError, normalize

    s = load_settings()
    now = _now(s.timezone)
    try:
        raw = json.loads(Path(args.file).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as err:
        print(f"ОШИБКА: не удалось прочитать JSON: {err}")
        return 2
    try:
        digest = normalize(raw)
    except DigestError as err:
        print(f"ОШИБКА: {err}")
        return 2

    date = args.date or now.date().isoformat()
    path = storage.issue_path(s.data_dir, date)
    if path.exists() and not args.replace:
        print(f"ОШИБКА: выпуск за {date} уже есть ({path}). Добавьте --replace, чтобы заменить его.")
        return 3

    issues = storage.load_all(s.data_dir)
    removed = storage.drop_repeats(digest, storage.recent_urls(issues, date))
    if len(digest["news"]) < 3:
        print("ОШИБКА: после удаления повторов осталось меньше 3 новостей. Повторы: " + "; ".join(removed))
        return 2

    issue = {
        "number": storage.next_number(issues, s.start_number, date),
        "date": date,
        "generated_at": now.isoformat(),
        "model": str(raw.get("model") or "Claude, задача по расписанию"),
        "media_checked": False,
        **digest,
    }
    storage.save(s.data_dir, issue)

    with_image = sum(1 for n in digest["news"] + digest["guides"] if n.get("image_url"))
    with_video = sum(1 for n in digest["news"] + digest["guides"] if n.get("video_urls"))
    print(f"Сохранён {path}: выпуск #{issue['number']} за {date}.")
    print(
        f"Мнений: {len(digest['opinions'])}, новостей: {len(digest['news'])}, гайдов: {len(digest['guides'])}. "
        f"Картинок указано: {with_image}, видео: {with_video} (остальное GitHub поищет на страницах первоисточников)."
    )
    if removed:
        print("Убраны как повторы прошлых выпусков: " + "; ".join(removed))
    return 0


def cmd_enrich(args: argparse.Namespace) -> int:
    from .media import enrich

    s = load_settings()
    done = 0
    for issue in storage.load_all(s.data_dir):
        if issue.get("media_checked") and not args.all:
            continue
        log.info("Ищу картинки и видео для выпуска #%s (%s)", issue.get("number"), issue.get("date"))
        enrich(issue, check_images=s.check_images)
        issue["media_checked"] = True
        storage.save(s.data_dir, issue)
        done += 1
    log.info("Обработано выпусков: %d", done)
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    from .render import build_site

    s = load_settings()
    out = build_site(storage.load_all(s.data_dir), s)
    log.info("Сайт собран в %s", out)
    return 0


def cmd_media(args: argparse.Namespace) -> int:
    from .media import fetch_page_media

    print(json.dumps(fetch_page_media(args.url), ensure_ascii=False, indent=2))
    return 0


def cmd_notify(args: argparse.Namespace) -> int:
    from .telegram import send

    s = load_settings()
    if not (s.telegram_token and s.telegram_chat_id):
        log.info("Telegram не настроен (TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID) — пропускаю.")
        return 0
    issues = storage.load_all(s.data_dir)
    if not issues:
        log.warning("Нет выпусков для анонса.")
        return 0
    return 0 if send(issues[0], s.telegram_token, s.telegram_chat_id, s.site_title, s.site_url) else 1


# ---------- режим с API ----------

def cmd_run(args: argparse.Namespace) -> int:
    from .collect import collect
    from .media import enrich
    from .render import build_site

    s = load_settings()
    now = _now(s.timezone)
    date = args.date or now.date().isoformat()
    issues = storage.load_all(s.data_dir)

    if not args.force and storage.issue_path(s.data_dir, date).exists():
        log.info("Выпуск за %s уже есть (--force, чтобы собрать заново). Пересобираю сайт.", date)
        build_site(issues, s)
        return 0

    digest, usage = collect(s, now, storage.recent_headlines(issues, date))
    removed = storage.drop_repeats(digest, storage.recent_urls(issues, date))
    if removed:
        log.info("Убраны повторы прошлых выпусков: %s", "; ".join(removed))
    if s.fetch_media:
        enrich(digest, check_images=s.check_images)

    issue = {
        "number": storage.next_number(issues, s.start_number, date),
        "date": date,
        "generated_at": now.isoformat(),
        "model": s.model,
        "usage": usage,
        "media_checked": s.fetch_media,
        **digest,
    }
    path = storage.save(s.data_dir, issue)
    log.info("Сохранён %s", path)

    issues = [i for i in issues if i.get("date") != date] + [issue]
    issues.sort(key=lambda i: i["date"], reverse=True)
    out = build_site(issues, s)
    log.info("Сайт собран в %s", out)
    if args.notify:
        return cmd_notify(args)
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    p = argparse.ArgumentParser(prog="digest", description="Ежедневный AI-дайджест")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("recent", help="прошлые выпуски и номер следующего")
    r.add_argument("--days", type=int, default=4)
    r.set_defaults(func=cmd_recent)

    a = sub.add_parser("add", help="проверить черновик и сохранить выпуск")
    a.add_argument("file")
    a.add_argument("--date", help="дата выпуска ГГГГ-ММ-ДД (по умолчанию сегодня)")
    a.add_argument("--replace", action="store_true", help="заменить выпуск за эту дату")
    a.set_defaults(func=cmd_add)

    e = sub.add_parser("enrich", help="картинки и видео для выпусков, где их ещё не искали")
    e.add_argument("--all", action="store_true", help="пройти заново по всем выпускам")
    e.set_defaults(func=cmd_enrich)

    sub.add_parser("build", help="собрать сайт").set_defaults(func=cmd_build)
    sub.add_parser("notify", help="анонс в Telegram").set_defaults(func=cmd_notify)
    m = sub.add_parser("media", help="проверить извлечение медиа со страницы")
    m.add_argument("url")
    m.set_defaults(func=cmd_media)

    run = sub.add_parser("run", help="[режим с API] собрать выпуск через Claude API")
    run.add_argument("--force", action="store_true")
    run.add_argument("--date")
    run.add_argument("--notify", action="store_true")
    run.set_defaults(func=cmd_run)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
