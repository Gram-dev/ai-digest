import json
from pathlib import Path

from digest import storage
from digest.config import Settings
from digest.render import build_site, rich
from digest.schema import DigestError, normalize
from digest.telegram import LIMIT, build_message


def _issue(date, number, title="Новость"):
    return {
        "number": number,
        "date": date,
        "generated_at": f"{date}T07:00:00+03:00",
        "model": "claude-sonnet-5-5",
        "lead": "Главное за сутки",
        "opinions": [{"author": "Итан Моллик", "context": "профессор Уортона", "quote": "Цитата", "url": "https://x.com/emollick/status/1"}],
        "news": [
            {
                "title": f"{title} <script>alert(1)</script>",
                "body": "Первый абзац **важно**.\n\nГлавное:\n- пункт один\n- пункт два",
                "primary_url": "https://example.com/a",
                "sources": [{"name": "Example", "url": "https://example.com/a"}, {"name": "Reuters", "url": "https://reuters.com/a"}],
                "video_urls": [],
                "about_person": False,
                "media": {"image": None, "image_page": None, "video": {"kind": "youtube", "id": "AbCdEfGhIjK", "url": "https://www.youtube.com/watch?v=AbCdEfGhIjK"}},
            },
            {
                "title": "Вторая",
                "body": "Текст",
                "primary_url": "https://example.com/b",
                "sources": [{"name": "Example", "url": "https://example.com/b"}],
                "media": {"image": "https://example.com/b.png", "image_page": "https://example.com/b", "video": {"kind": "x", "url": "https://x.com/a/status/2"}},
            },
        ],
        "guides": [],
    }


def test_rich_formatting_and_escape():
    html = str(rich("Абзац <b>x</b> **жирно**\n\n- один\n- два\nхвост"))
    assert "&lt;b&gt;x&lt;/b&gt;" in html and "<b>жирно</b>" in html
    assert "<ul><li>один</li><li>два</li></ul>" in html
    assert html.endswith("<p>хвост</p>")


def test_build_site(tmp_path):
    s = Settings(site_dir=tmp_path / "site", site_url="https://u.github.io/r/")
    issues = [_issue("2026-12-01", 2), _issue("2026-11-30", 1, "Вчерашняя")]
    out = build_site(issues, s)
    index = (out / "index.html").read_text()
    page = (out / "issues" / "2026-11-30.html").read_text()
    assert "AI дайджест #2" in index and "1 декабря 2026, вторник" in index
    assert "&lt;script&gt;" in index and "<script>alert" not in index
    assert "i.ytimg.com/vi/AbCdEfGhIjK" in index
    assert 'src="https://example.com/b.png"' in index and "twitter-tweet" in index and "widgets.js" in index
    assert 'id="archive"' in index and "issues/2026-11-30.html" in index
    assert ">твит<" in page  # ссылка на пост в X в разделе «Мнения»
    assert "#2, 1 декабря →" in page
    assert (out / "style.css").exists() and (out / "app.js").exists() and (out / ".nojekyll").exists()
    feed = (out / "feed.xml").read_text()
    assert "<link>https://u.github.io/r/issues/2026-12-01.html</link>" in feed


def test_storage_numbers_and_repeats(tmp_path):
    a, b = _issue("2026-11-29", 36), _issue("2026-11-30", 37)
    storage.save(tmp_path, a)
    storage.save(tmp_path, b)
    issues = storage.load_all(tmp_path)
    assert [i["number"] for i in issues] == [37, 36]
    assert storage.next_number(issues, 1, "2026-12-01") == 38
    assert storage.next_number(issues, 1, "2026-11-30") == 37  # перезапуск того же дня
    assert storage.next_number([], 5, "2026-12-01") == 5
    digest = {
        "news": [{"title": "Старое", "primary_url": "https://example.com/a"}, {"title": "Новое", "primary_url": "https://new.com"}],
        "guides": [],
    }
    assert storage.drop_repeats(digest, storage.recent_urls(issues, "2026-12-01")) == ["Старое"]
    assert digest["news"] == [{"title": "Новое", "primary_url": "https://new.com"}]
    assert json.loads((tmp_path / "2026-11-30.json").read_text())["number"] == 37


def test_normalize():
    raw = {
        "lead": " Главное ",
        "opinions": [{"author": "A", "context": "", "quote": "Q", "url": "не ссылка"}],
        "news": [
            {"title": "T1", "body": "B", "primary_url": "https://a.com/1", "sources": []},
            {"title": "T2", "body": "B", "primary_url": "плохо", "sources": [{"name": "", "url": "https://b.com/2"}]},
            {"title": "T3", "body": "B", "primary_url": "https://c.com/3", "sources": [{"name": "C", "url": "https://c.com/3"}], "video_urls": ["https://youtu.be/AbCdEfGhIjK", "мусор"]},
            {"title": "", "body": "B", "primary_url": "https://d.com", "sources": []},
        ],
    }
    d = normalize(raw)
    assert d["lead"] == "Главное" and d["opinions"] == [] and len(d["news"]) == 3
    assert d["news"][0]["sources"][0]["url"] == "https://a.com/1"
    assert d["news"][1]["primary_url"] == "https://b.com/2" and d["news"][1]["sources"][0]["name"] == "b.com"
    assert d["news"][2]["video_urls"] == ["https://youtu.be/AbCdEfGhIjK"]
    try:
        normalize({"news": raw["news"][:1]})
    except DigestError:
        pass
    else:
        raise AssertionError("ожидалась ошибка")


def test_telegram_message_fits():
    issue = _issue("2026-12-01", 2)
    issue["news"] = issue["news"] * 200
    msg = build_message(issue, "AI дайджест", "https://u.github.io/r/")
    assert len(msg) <= LIMIT + 100
    assert msg.startswith("<b>AI дайджест #2</b>") and "Читать выпуск полностью" in msg
    assert "<script>" not in msg


def test_extra_pages_copied(tmp_path):
    from digest.render import copy_pages

    src = tmp_path / "pages"
    (src / "demo").mkdir(parents=True)
    (src / "demo" / "index.html").write_text("<!doctype html><title>demo</title>", encoding="utf-8")
    (src / "soc").mkdir()  # зарезервированное имя не перезаписывает раздел SOC
    s = Settings(site_dir=tmp_path / "site")
    build_site([], s)
    assert copy_pages(s, src) == ["demo"]
    assert (tmp_path / "site" / "demo" / "index.html").read_text(encoding="utf-8").startswith("<!doctype html>")
