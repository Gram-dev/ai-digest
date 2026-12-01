"""Режим без API: черновик от Claude → add → enrich (на GitHub) → build."""

import json
from pathlib import Path

import pytest

from digest import main as cli
from digest import media

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "2026-12-01.json"


def _draft():
    issue = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    for key in ("number", "date", "generated_at", "usage", "media_checked"):
        issue.pop(key, None)
    for it in issue["news"] + issue["guides"]:
        it.pop("media", None)
    issue["model"] = "Claude, задача по расписанию"
    return issue


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("DIGEST_DATA_DIR", str(tmp_path / "issues"))
    monkeypatch.setenv("DIGEST_SOC_DATA_DIR", str(tmp_path / "soc"))
    monkeypatch.setenv("DIGEST_SITE_DIR", str(tmp_path / "site"))
    monkeypatch.setenv("DIGEST_SITE_URL", "https://gram-dev.github.io/ai-digest/")
    return tmp_path


def test_full_flow(env, monkeypatch, capsys):
    draft = _draft()
    draft["news"][4]["image_url"] = "https://mistral.ai/og.png"          # картинку нашёл Claude
    draft["news"][0]["about_person"] = True                              # обложка — портрет
    path = env / "draft.json"
    path.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")

    assert cli.main(["recent"]) == 0
    assert "Прошлых выпусков нет" in capsys.readouterr().out

    assert cli.main(["add", str(path), "--date", "2026-12-01"]) == 0
    out = capsys.readouterr().out
    assert "выпуск #1 за 2026-12-01" in out and "новостей: 6" in out and "Картинок указано: 1" in out

    # повторный add без --replace запрещён, с --replace — разрешён
    assert cli.main(["add", str(path), "--date", "2026-12-01"]) == 3
    assert cli.main(["add", str(path), "--date", "2026-12-01", "--replace"]) == 0
    capsys.readouterr()

    # GitHub: сеть подменяем — первоисточник отдаёт og:image и YouTube
    calls = []

    def fake_fetch(url, client=None):
        calls.append(url)
        if "mistral" in url:  # у этого первоисточника видео нет
            return {"image": url + "/og.png", "video": None}
        return {"image": url + "/og.png", "video": {"kind": "youtube", "id": "AbCdEfGhIjK", "url": "https://www.youtube.com/watch?v=AbCdEfGhIjK"}}

    monkeypatch.setattr(media, "fetch_page_media", fake_fetch)
    monkeypatch.setattr(media, "image_ok", lambda url, client: True)
    assert cli.main(["enrich"]) == 0

    saved = json.loads((env / "issues" / "2026-12-01.json").read_text(encoding="utf-8"))
    assert saved["media_checked"] is True
    n = saved["news"]
    assert n[0]["media"]["image"] is None                                   # about_person — без картинки
    assert n[0]["media"]["video"]["kind"] == "youtube"                      # видео первоисточника остаётся
    assert n[4]["media"]["image"] == "https://mistral.ai/og.png"            # картинка от Claude важнее
    assert n[5]["media"]["video"]["id"] == "-RXS0C9nrKU"                    # видео от Claude важнее
    assert all(u.startswith(("https://darioamodei", "https://openai", "https://x.com", "https://developer.nvidia",
                             "https://mistral", "https://www.aboutamazon", "https://support.google", "https://aws.amazon"))
               for u in calls)                                              # страницы СМИ не открываются

    # второй enrich ничего не трогает
    calls.clear()
    assert cli.main(["enrich"]) == 0 and calls == []

    assert cli.main(["build"]) == 0
    index = (env / "site" / "index.html").read_text(encoding="utf-8")
    assert "AI дайджест #1" in index and "https://mistral.ai/og.png" in index and "i.ytimg.com/vi/-RXS0C9nrKU" in index


def test_add_rejects_bad_draft(env, capsys):
    bad = env / "bad.json"
    bad.write_text('{"lead": "x", "news": []}', encoding="utf-8")
    assert cli.main(["add", str(bad)]) == 2
    assert "ОШИБКА" in capsys.readouterr().out
    broken = env / "broken.json"
    broken.write_text("{не json", encoding="utf-8")
    assert cli.main(["add", str(broken)]) == 2
