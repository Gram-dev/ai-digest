"""Формат выпуска SOC-дайджеста и проверка черновика."""

from __future__ import annotations

import re
from typing import Any

from .schema import DigestError, _clean_item, _clean_str, _is_url

# Разделы с материалами, у которых есть первоисточник и медиа
ITEM_KEYS = ("incidents", "vulnerabilities", "tools", "career")

_TECH = re.compile(r"^T\d{4}(?:\.\d{3})?$")
_CVE = re.compile(r"^CVE-\d{4}-\d{4,7}$", re.I)
_BDU = re.compile(r"^BDU:\d{4}-\d{5}$", re.I)


def technique_url(tid: str) -> str:
    return "https://attack.mitre.org/techniques/" + tid.replace(".", "/") + "/"


def _str_list(value: Any) -> list[str]:
    return [v.strip() for v in value or [] if isinstance(v, str) and v.strip()]


def _links(value: Any) -> list[dict[str, str]]:
    out = []
    for link in value or []:
        if isinstance(link, dict) and _is_url(link.get("url")):
            out.append({"name": _clean_str(link.get("name")) or link["url"], "url": link["url"].strip()})
    return out


def _techniques(value: Any) -> list[dict[str, str]]:
    out, seen = [], set()
    for t in value or []:
        if isinstance(t, str):
            t = {"id": t}
        if not isinstance(t, dict):
            continue
        tid = _clean_str(t.get("id")).upper()
        if _TECH.match(tid) and tid not in seen:
            seen.add(tid)
            out.append({"id": tid, "name": _clean_str(t.get("name")), "url": technique_url(tid)})
    return out


def _incident(raw: dict[str, Any]) -> dict[str, Any] | None:
    item = _clean_item(raw)
    if not item:
        return None
    soc = raw.get("soc") if isinstance(raw.get("soc"), dict) else {}
    item["soc"] = {
        "techniques": _techniques(soc.get("techniques")),
        "logs": _clean_str(soc.get("logs")),
        "ioc_url": soc["ioc_url"].strip() if _is_url(soc.get("ioc_url")) else "",
    }
    return item


def _vulnerability(raw: dict[str, Any]) -> dict[str, Any] | None:
    item = _clean_item(raw)
    if not item:
        return None
    ids = []
    for v in _str_list(raw.get("cve")):
        v = v.upper()
        if _CVE.match(v):
            ids.append({"id": v, "url": f"https://nvd.nist.gov/vuln/detail/{v}"})
        elif _BDU.match(v):
            ids.append({"id": v, "url": f"https://bdu.fstec.ru/vul/{v.split(':')[1]}"})
    item.update(
        {
            "ids": ids,
            "cvss": _clean_str(str(raw.get("cvss") or "")),
            "exploited": bool(raw.get("exploited")),
            "patch": _clean_str(raw.get("patch")),
            "detect": _clean_str(raw.get("detect")),
        }
    )
    return item


def normalize_soc(raw: dict[str, Any]) -> dict[str, Any]:
    """Чистит черновик SOC-выпуска. Бросает DigestError с понятным текстом."""
    if not isinstance(raw, dict):
        raise DigestError("Ожидался объект с полями lead, incidents, vulnerabilities, tools, deep_dive, terms, career, quiz.")

    incidents = [i for i in (_incident(x) for x in raw.get("incidents") or [] if isinstance(x, dict)) if i]
    vulns = [i for i in (_vulnerability(x) for x in raw.get("vulnerabilities") or [] if isinstance(x, dict)) if i]
    tools = [i for i in (_clean_item(x) for x in raw.get("tools") or [] if isinstance(x, dict)) if i]
    career = [i for i in (_clean_item(x) for x in raw.get("career") or [] if isinstance(x, dict)) if i]

    dd = raw.get("deep_dive") if isinstance(raw.get("deep_dive"), dict) else {}
    query = dd.get("query") if isinstance(dd.get("query"), dict) else {}
    deep_dive = {
        "title": _clean_str(dd.get("title")),
        "body": _clean_str(dd.get("body")),
        "tags": _str_list(dd.get("tags")),
        "query": {"lang": _clean_str(query.get("lang")), "code": (query.get("code") or "").strip("\n")}
        if _clean_str(query.get("code"))
        else None,
        "links": _links(dd.get("links")),
    }

    terms = []
    for t in raw.get("terms") or []:
        if isinstance(t, dict) and _clean_str(t.get("term")) and _clean_str(t.get("definition")):
            terms.append(
                {
                    "term": _clean_str(t["term"]),
                    "ru": _clean_str(t.get("ru")),
                    "definition": _clean_str(t["definition"]),
                    "tags": _str_list(t.get("tags")),
                }
            )

    q = raw.get("quiz") if isinstance(raw.get("quiz"), dict) else {}
    quiz = {"question": _clean_str(q.get("question")), "answer": _clean_str(q.get("answer"))}

    problems = []
    if len(incidents) < 2:
        problems.append(f"в incidents {len(incidents)} годных сюжетов, нужно хотя бы 2")
    if len(incidents) + len(vulns) < 4:
        problems.append("вместе в incidents и vulnerabilities нужно хотя бы 4 материала")
    if not (deep_dive["title"] and deep_dive["body"]):
        problems.append("нет разбора дня (deep_dive.title и deep_dive.body)")
    if not terms:
        problems.append("нет терминов дня (terms: term, ru, definition)")
    if not (quiz["question"] and quiz["answer"]):
        problems.append("нет вопроса для самопроверки (quiz.question и quiz.answer)")
    if problems:
        raise DigestError(
            "Черновик неполный: " + "; ".join(problems) + ". У каждого материала нужны title, body и рабочая ссылка в sources."
        )

    return {
        "lead": _clean_str(raw.get("lead")),
        "incidents": incidents,
        "vulnerabilities": vulns,
        "tools": tools,
        "deep_dive": deep_dive,
        "terms": terms,
        "career": career,
        "quiz": quiz,
    }
