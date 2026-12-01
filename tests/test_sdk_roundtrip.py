"""Прогон через настоящий SDK anthropic с подставным HTTP-сервером (без сети и ключа)."""

import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

anthropic = pytest.importorskip("anthropic")
import httpx2 as httpx  # SDK anthropic 2.x работает поверх httpx2

from digest.collect import collect
from digest.config import Settings


def _sse(events):
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e, ensure_ascii=False)}\n\n" for e in events)


def _message(blocks, stop, searches=0):
    events = [
        {
            "type": "message_start",
            "message": {
                "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-sonnet-5-5",
                "content": [], "stop_reason": None, "stop_sequence": None,
                "usage": {"input_tokens": 5000, "output_tokens": 1},
            },
        }
    ]
    for i, (start, partial) in enumerate(blocks):
        events.append({"type": "content_block_start", "index": i, "content_block": start})
        if partial is not None:
            events.append({"type": "content_block_delta", "index": i, "delta": {"type": "input_json_delta", "partial_json": partial}})
        events.append({"type": "content_block_stop", "index": i})
    events.append({
        "type": "message_delta",
        "delta": {"stop_reason": stop, "stop_sequence": None},
        "usage": {"output_tokens": 300, "server_tool_use": {"web_search_requests": searches}},
    })
    events.append({"type": "message_stop"})
    return _sse(events)


NEWS = [
    {"title": f"Новость {i}", "body": "Текст", "primary_url": f"https://ex.com/{i}", "sources": [{"name": "Ex", "url": f"https://ex.com/{i}"}]}
    for i in range(4)
]

FIRST = _message(
    [
        ({"type": "server_tool_use", "id": "srvtoolu_1", "name": "web_search", "input": {}}, json.dumps({"query": "AI news today"})),
        (
            {
                "type": "web_search_tool_result",
                "tool_use_id": "srvtoolu_1",
                "content": [{"type": "web_search_result", "url": "https://ex.com/0", "title": "Ex", "encrypted_content": "ENC123", "page_age": "1 hour ago"}],
            },
            None,
        ),
    ],
    "pause_turn",
    searches=1,
)
SECOND = _message(
    [({"type": "tool_use", "id": "toolu_1", "name": "publish_digest", "input": {}},
      json.dumps({"lead": "Главное", "opinions": [], "news": NEWS, "guides": []}, ensure_ascii=False))],
    "tool_use",
)


def test_roundtrip_with_real_sdk():
    bodies = []
    replies = [FIRST, SECOND]

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=replies.pop(0))

    client = anthropic.Anthropic(api_key="test", http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    digest, usage = collect(Settings(), datetime(2026, 12, 1, 7, tzinfo=ZoneInfo("Europe/Moscow")), [], client=client)

    assert len(digest["news"]) == 4
    assert usage["web_searches"] == 1 and usage["input_tokens"] == 10000
    first, second = bodies
    assert first["stream"] is True and first["model"] == "claude-sonnet-5-5"
    assert first["tools"][0] == {"type": "web_search_20250305", "name": "web_search", "max_uses": 25}
    assert first["tools"][1]["name"] == "publish_digest"
    # после pause_turn ход ассистента отправлен обратно без изменений, включая encrypted_content
    sent_back = second["messages"][-1]
    assert sent_back["role"] == "assistant"
    assert [b["type"] for b in sent_back["content"]] == ["server_tool_use", "web_search_tool_result"]
    assert sent_back["content"][0]["input"] == {"query": "AI news today"}
    assert sent_back["content"][1]["content"][0]["encrypted_content"] == "ENC123"
