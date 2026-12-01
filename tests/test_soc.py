"""SOC-дайджест: проверка черновика, сохранение, медиа, сайт и база знаний."""

import copy
import json
from pathlib import Path

import pytest

from digest import main as cli
from digest import media
from digest.render import knowledge
from digest.schema import DigestError
from digest.soc_schema import normalize_soc, technique_url

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "soc-2026-12-01.json"


def _draft():
    issue = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    for key in ("number", "date", "generated_at", "media_checked"):
        issue.pop(key, None)
    for key in ("incidents", "vulnerabilities", "tools", "career"):
        for it in issue[key]:
            it.pop("media", None)
            if key == "vulnerabilities":  # в черновике CVE — списком строк
                it["cve"] = [c["id"] for c in it.pop("ids")]
    return issue


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("DIGEST_DATA_DIR", str(tmp_path / "ai"))
    monkeypatch.setenv("DIGEST_SOC_DATA_DIR", str(tmp_path / "soc"))
    monkeypatch.setenv("DIGEST_SITE_DIR", str(tmp_path / "site"))
    monkeypatch.setenv("DIGEST_SITE_URL", "https://gram-dev.github.io/ai-digest/")
    return tmp_path


def test_normalize_soc_fields():
    d = normalize_soc(_draft())
    inc = d["incidents"][2]
    assert [t["id"] for t in inc["soc"]["techniques"]] == ["T1566.001", "T1204.002", "T1219", "T1555.003"]
    assert inc["soc"]["techniques"][0]["url"] == "https://attack.mitre.org/techniques/T1566/001/"
    v = d["vulnerabilities"][0]
    assert v["ids"] == [{"id": "CVE-2026-61500", "url": "https://nvd.nist.gov/vuln/detail/CVE-2026-61500"}]
    assert v["exploited"] is True and v["cvss"] == "9.8"
    assert d["deep_dive"]["query"]["lang"].startswith("KQL") and "DeviceProcessEvents" in d["deep_dive"]["query"]["code"]
    assert len(d["terms"]) == 3 and d["quiz"]["question"]


def test_normalize_soc_cleans_bad_values():
    raw = _draft()
    raw["incidents"][0]["soc"]["techniques"] = ["T1190", "выдумка", {"id": "t1059.001"}, "T1190"]
    raw["vulnerabilities"][0]["cve"] = ["CVE-2026-61500", "не CVE", "BDU:2026-01234"]
    d = normalize_soc(raw)
    assert [t["id"] for t in d["incidents"][0]["soc"]["techniques"]] == ["T1190", "T1059.001"]
    assert [i["id"] for i in d["vulnerabilities"][0]["ids"]] == ["CVE-2026-61500", "BDU:2026-01234"]
    assert d["vulnerabilities"][0]["ids"][1]["url"] == "https://bdu.fstec.ru/vul/2026-01234"
    assert technique_url("T1003") == "https://attack.mitre.org/techniques/T1003/"


def test_normalize_soc_reports_what_is_missing():
    raw = _draft()
    raw["incidents"] = raw["incidents"][:1]
    raw.pop("quiz")
    raw["deep_dive"] = {}
    with pytest.raises(DigestError) as err:
        normalize_soc(raw)
    msg = str(err.value)
    assert "incidents" in msg and "разбора дня" in msg and "самопроверки" in msg


def test_soc_flow(env, monkeypatch, capsys):
    path = env / "soc-draft.json"
    path.write_text(json.dumps(_draft(), ensure_ascii=False), encoding="utf-8")

    assert cli.main(["--channel", "soc", "recent"]) == 0
    assert "Прошлых выпусков нет" in capsys.readouterr().out
    assert cli.main(["--channel", "soc", "add", str(path), "--date", "2026-12-01"]) == 0
    out = capsys.readouterr().out
    assert "выпуск #1 за 2026-12-01" in out and "Инцидентов: 5" in out

    # второй день: повтор первоисточника убирается, разборы и термины видны в recent
    day2 = _draft()
    for n in (0, 1):
        day2["incidents"][n]["title"] = f"Новый сюжет {n}"
        day2["incidents"][n]["primary_url"] = f"https://example.org/new{n}"
        day2["incidents"][n]["sources"] = [{"name": "Ex", "url": f"https://example.org/new{n}"}]
    day2["terms"] = [{"term": "dwell time", "ru": "повтор", "definition": "дубль"}, {"term": "SIEM", "ru": "", "definition": "Система сбора событий."}]
    (env / "d2.json").write_text(json.dumps(day2, ensure_ascii=False), encoding="utf-8")
    assert cli.main(["--channel", "soc", "add", str(env / "d2.json"), "--date", "2026-12-02"]) == 0
    out = capsys.readouterr().out
    assert "выпуск #2" in out and "Убраны как повторы" in out
    saved = json.loads((env / "soc" / "2026-12-02.json").read_text(encoding="utf-8"))
    assert [i["title"] for i in saved["incidents"]] == ["Новый сюжет 0", "Новый сюжет 1"]  # остальные — повторы вчерашнего

    capsys.readouterr()
    monkeypatch.setattr(media, "fetch_page_media", lambda url, client=None: {"image": url + "/og.png", "video": None})
    monkeypatch.setattr(media, "image_ok", lambda url, client: True)
    assert cli.main(["enrich"]) == 0
    first = json.loads((env / "soc" / "2026-12-01.json").read_text(encoding="utf-8"))
    assert first["media_checked"] is True
    assert first["incidents"][0]["media"]["image"].endswith("/og.png")
    assert first["incidents"][2]["media"]["image"] is None  # about_person

    assert cli.main(["build"]) == 0
    site = env / "site"
    soc_index = (site / "soc" / "index.html").read_text(encoding="utf-8")
    assert "SOC-дайджест #2" in soc_index and 'id="archive"' in soc_index
    page = (site / "soc" / "issues" / "2026-12-01.html").read_text(encoding="utf-8")
    assert "Глазами SOC" in page and "attack.mitre.org/techniques/T1566/001/" in page
    assert "Эксплуатируется в атаках" in page and "nvd.nist.gov/vuln/detail/CVE-2026-61500" in page
    assert "DeviceProcessEvents" in page and "Показать ответ" in page
    assert 'href="../../index.html"' in page  # ссылка на AI-раздел из выпуска SOC
    kb = (site / "soc" / "knowledge.html").read_text(encoding="utf-8")
    assert kb.count('class="term kb-item"') == 4  # 3 + SIEM, «dwell time» не дублируется
    ai_index = (site / "index.html").read_text(encoding="utf-8")
    assert 'href="soc/index.html"' in ai_index
    feed = (site / "soc" / "feed.xml").read_text(encoding="utf-8")
    assert "https://gram-dev.github.io/ai-digest/soc/issues/2026-12-01.html" in feed


def test_knowledge_groups():
    a = normalize_soc(_draft())
    b = copy.deepcopy(a)
    b["deep_dive"] = {**b["deep_dive"], "title": "Kerberoasting", "tags": ["Credential Access"]}
    issues = [{"date": "2026-12-02", "number": 2, **b}, {"date": "2026-12-01", "number": 1, **a}]
    kb = knowledge(issues)
    assert [d["title"] for d in kb["dives"]][0] == "Kerberoasting"          # новые сверху
    assert [g for g, _ in kb["dive_groups"]] == ["Command and Control", "Credential Access"]
    assert [t["number"] for t in kb["terms"]] == [1, 1, 1]                   # термин — из первого выпуска
