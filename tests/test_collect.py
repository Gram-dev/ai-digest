from datetime import datetime
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("anthropic")
from digest import collect as collect_mod  # noqa: E402
from digest.config import Settings


def _news(n):
    return [
        {
            "title": f"Новость {i}",
            "body": "Текст.\n\n- пункт 1\n- пункт 2",
            "primary_url": f"https://example.com/{i}",
            "sources": [{"name": "Example", "url": f"https://example.com/{i}"}, {"name": "Reuters", "url": f"https://reuters.com/{i}"}],
        }
        for i in range(n)
    ]


def _resp(stop, *blocks):
    usage = NS(input_tokens=1000, output_tokens=200, cache_read_input_tokens=0, server_tool_use=NS(web_search_requests=2))
    return NS(stop_reason=stop, content=list(blocks), usage=usage)


def _publish(id_, news):
    return NS(type="tool_use", id=id_, name="publish_digest", input={"lead": "Главное", "opinions": [], "news": news, "guides": []})


def test_collect_flow(monkeypatch):
    """pause_turn → выпуск с ошибкой → исправленный выпуск."""
    replies = [
        _resp("pause_turn", NS(type="server_tool_use", id="srv1", name="web_search", input={"query": "ai news"})),
        _resp("tool_use", NS(type="text", text="Готово"), _publish("tu1", _news(2))),
        _resp("tool_use", _publish("tu2", _news(5))),
    ]
    sent = []

    def fake_call(client, **kw):
        sent.append([dict(m) for m in kw["messages"]])
        assert kw["tools"][0]["type"] == "web_search_20250305"
        assert kw["tools"][1]["name"] == "publish_digest"
        return replies.pop(0)

    monkeypatch.setattr(collect_mod, "_call", fake_call)
    now = datetime(2026, 12, 1, 7, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    digest, usage = collect_mod.collect(Settings(), now, ["Старая новость"], client=object())

    assert len(digest["news"]) == 5
    assert usage["web_searches"] == 6
    assert usage["estimated_cost_usd"] == pytest.approx(3 * (1000 * 2 + 200 * 10) / 1e6 + 6 * 0.01)
    # после pause_turn последним сообщением идёт ход ассистента — продолжение того же хода
    assert sent[1][-1]["role"] == "assistant"
    # на неполный выпуск ушла ошибка с tool_result
    err = sent[2][-1]["content"][0]
    assert err["type"] == "tool_result" and err["tool_use_id"] == "tu1" and err["is_error"]


def test_prompt_has_window_and_recent():
    now = datetime(2026, 12, 1, 7, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    text = collect_mod.build_prompt(Settings(), now, ["Anthropic выпустила X"])
    assert "01.12.2026 07:00" in text
    assert "30.11.2026 05:00" in text  # окно 26 часов
    assert "- Anthropic выпустила X" in text
    assert "{{" not in text


def test_gives_up(monkeypatch):
    monkeypatch.setattr(collect_mod, "_call", lambda client, **kw: _resp("end_turn", NS(type="text", text="...")))
    with pytest.raises(RuntimeError):
        collect_mod.collect(Settings(), datetime.now(ZoneInfo("UTC")), [], client=object())
