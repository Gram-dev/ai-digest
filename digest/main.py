"""Командная строка.

Основной режим — без API: выпуск пишет Claude (задача по расписанию), GitHub собирает сайт.

    Раздел выбирается флагом перед командой: python -m digest --channel soc add draft.json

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

def _keys(channel: str) -> tuple[str, ...]:
    from .soc_schema import ITEM_KEYS

    return ITEM_KEYS if channel == "soc" else ("news", "guides")


def _start(s, channel: str) -> int:
    return s.soc_start_number if channel == "soc" else s.start_number


def cmd_recent(args: argparse.Namespace) -> int:
    s = load_settings()
    ch = args.channel
    data_dir = s.channel_dir(ch)
    now = _now(s.timezone)
    today = now.date().isoformat()
    issues = storage.load_all(data_dir)
    title = s.soc_title if ch == "soc" else s.site_title
    print(f"{title}. Сейчас: {now.strftime('%d.%m.%Y %H:%M')} ({s.timezone}). Дата выпуска: {today}.")
    existing = [i for i in issues if i.get("date") == today]
    if existing:
        print(f"Выпуск за сегодня уже есть (model: {existing[0].get('model', '')}).")
    else:
        print("Выпуска за сегодня ещё нет.")
    print(f"Номер выпуска за сегодня: {storage.next_number(issues, _start(s, ch), today)}.")
    recent = [i for i in issues if i.get("date", "") < today][: args.days]
    if not recent:
        print("Прошлых выпусков нет — это первый.")
    else:
        print(f"\nУже было в последних {len(recent)} выпусках (не повторять без существенного развития):")
        for issue in recent:
            print(f"\n#{issue['number']} — {issue['date']}")
            for n in storage.items(issue, _keys(ch)):
                print(f"  - {n['title']}  <{n['primary_url']}>")
    if ch == "soc" and issues:
        from .render import knowledge

        kb = knowledge(issues)
        print("\nРазборы дня, которые уже были (не повторять):")
        for d in kb["dives"]:
            print(f"  - {d['title']}")
        print("\nТермины, которые уже были (не повторять):")
        print("  " + ", ".join(t["term"] for t in kb["terms"]))
    return 0


def cmd_add(args: argparse.Namespace) -> int:
    from .schema import DigestError, normalize
    from .soc_schema import normalize_soc

    s = load_settings()
    ch = args.channel
    keys = _keys(ch)
    data_dir = s.channel_dir(ch)
    now = _now(s.timezone)
    try:
        raw = json.loads(Path(args.file).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as err:
        print(f"ОШИБКА: не удалось прочитать JSON: {err}")
        return 2
    try:
        digest = normalize_soc(raw) if ch == "soc" else normalize(raw)
    except DigestError as err:
        print(f"ОШИБКА: {err}")
        return 2

    date = args.date or now.date().isoformat()
    path = storage.issue_path(data_dir, date)
    if path.exists() and not args.replace:
        print(f"ОШИБКА: выпуск за {date} уже есть ({path}). Добавьте --replace, чтобы заменить его.")
        return 3

    issues = storage.load_all(data_dir)
    removed = storage.drop_repeats(digest, storage.recent_urls(issues, date, keys=keys), keys=keys)
    main_key = "incidents" if ch == "soc" else "news"
    if len(digest[main_key]) < (2 if ch == "soc" else 3):
        print(f"ОШИБКА: после удаления повторов в {main_key} осталось слишком мало материалов. Повторы: " + "; ".join(removed))
        return 2

    issue = {
        "number": storage.next_number(issues, _start(s, ch), date),
        "date": date,
        "generated_at": now.isoformat(),
        "model": str(raw.get("model") or "Claude, задача по расписанию"),
        "media_checked": False,
        **digest,
    }
    storage.save(data_dir, issue)

    all_items = storage.items(issue, keys)
    with_image = sum(1 for n in all_items if n.get("image_url"))
    with_video = sum(1 for n in all_items if n.get("video_urls"))
    print(f"Сохранён {path}: выпуск #{issue['number']} за {date}.")
    if ch == "soc":
        print(
            f"Инцидентов: {len(digest['incidents'])}, уязвимостей: {len(digest['vulnerabilities'])}, "
            f"инструментов: {len(digest['tools'])}, терминов: {len(digest['terms'])}, карьера: {len(digest['career'])}."
        )
    else:
        print(f"Мнений: {len(digest['opinions'])}, новостей: {len(digest['news'])}, гайдов: {len(digest['guides'])}.")
    print(f"Картинок указано: {with_image}, видео: {with_video} (остальное GitHub поищет на страницах первоисточников).")
    if removed:
        print("Убраны как повторы прошлых выпусков: " + "; ".join(removed))
    return 0


def cmd_enrich(args: argparse.Namespace) -> int:
    from .media import enrich

    s = load_settings()
    done = 0
    for ch in ("ai", "soc"):
        data_dir = s.channel_dir(ch)
        for issue in storage.load_all(data_dir):
            if issue.get("media_checked") and not args.all:
                continue
            log.info("[%s] Ищу картинки и видео для выпуска #%s (%s)", ch, issue.get("number"), issue.get("date"))
            enrich(issue, check_images=s.check_images, keys=_keys(ch))
            issue["media_checked"] = True
            storage.save(data_dir, issue)
            done += 1
    log.info("Обработано выпусков: %d", done)
    return 0


def build_all(s) -> None:
    from .render import build_site, build_soc_site, copy_pages

    out = build_site(storage.load_all(s.data_dir), s)
    soc = build_soc_site(storage.load_all(s.soc_data_dir), s)
    extra = copy_pages(s)
    log.info("Сайт собран в %s (раздел SOC — %s; отдельные страницы: %s)", out, soc, ", ".join(extra) or "нет")


def cmd_build(args: argparse.Namespace) -> int:
    build_all(load_settings())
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

    s = load_settings()
    now = _now(s.timezone)
    date = args.date or now.date().isoformat()
    issues = storage.load_all(s.data_dir)

    if not args.force and storage.issue_path(s.data_dir, date).exists():
        log.info("Выпуск за %s уже есть (--force, чтобы собрать заново). Пересобираю сайт.", date)
        build_all(s)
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

    build_all(s)
    if args.notify:
        return cmd_notify(args)
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    p = argparse.ArgumentParser(prog="digest", description="Ежедневные дайджесты: AI и SOC")
    p.add_argument("--channel", choices=["ai", "soc"], default="ai", help="раздел: ai (по умолчанию) или soc")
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
