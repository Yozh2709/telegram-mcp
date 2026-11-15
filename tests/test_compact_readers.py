import json
from unittest.mock import AsyncMock

import pytest

from telegram_mcp.tools import compact_messages as compact
from telegram_mcp.tools import messages
from telegram_mcp.runtime import mcp


def row(mid, **extra):
    return {
        "id": mid,
        "sender_id": 77,
        "sender": "Example",
        "chat_id": -1001234567890,
        "message_url": f"https://t.me/c/1234567890/{mid}",
        "text": "hello",
        **extra,
    }


@pytest.mark.asyncio
async def test_default_mcp_schema_has_compact_controls_and_batch():
    tools = {tool.name: tool for tool in await mcp.list_tools()}
    for name in compact._DESCRIPTIONS:
        assert tools[name].annotations.readOnlyHint is True
        assert {"details", "preview_chars", "max_output_chars"} <= set(
            tools[name].inputSchema["properties"]
        )


@pytest.mark.asyncio
async def test_search_page_lookahead_and_continuation(monkeypatch):
    read = AsyncMock(return_value=json.dumps({"results": [row(3), row(2), row(1)]}))
    monkeypatch.setattr(messages, "search_messages", read)
    result = json.loads(
        await compact.search_messages(-1001234567890, "hello", limit=2, offset_id=10)
    )
    assert [r["id"] for r in result["results"]] == [3, 2]
    assert result["next_offset_id"] == 2 and result["has_more"]
    assert read.await_args.kwargs["offset_id"] == 10
    assert read.await_args.kwargs["limit"] == 3


@pytest.mark.asyncio
async def test_global_reduces_fetch_before_cursor_and_keeps_every_row(monkeypatch):
    async def read(**kwargs):
        size = kwargs["page_size"]
        return json.dumps(
            {
                "results": [row(i) for i in range(size)],
                "next_cursor": "after-this-page",
                "exhausted": False,
            }
        )

    call = AsyncMock(side_effect=read)
    monkeypatch.setattr(messages, "search_global", call)
    result = json.loads(await compact.search_global("hello", page_size=100, max_output_chars=3000))
    assert len(result["results"]) == call.await_args.kwargs["page_size"]
    assert len(result["results"]) < 100 and result["limit_reduced"]
    assert result["next_cursor"] == "after-this-page"


@pytest.mark.asyncio
async def test_global_empty_is_always_same_json_shape(monkeypatch):
    monkeypatch.setattr(
        messages, "search_global", AsyncMock(return_value="No messages found for this page.")
    )
    for details in (False, True):
        result = json.loads(await compact.search_global("none", details=details))
        assert result["results"] == [] and result["exhausted"] and result["next_cursor"] is None


@pytest.mark.asyncio
async def test_global_policy_filtered_page_keeps_cursor(monkeypatch):
    monkeypatch.setattr(
        messages,
        "search_global",
        AsyncMock(
            return_value=json.dumps(
                {"results": [], "exhausted": False, "next_cursor": "next-allowed-page"}
            )
        ),
    )
    result = json.loads(await compact.search_global("hello"))
    assert result["exhausted"] is False and result["next_cursor"] == "next-allowed-page"


@pytest.mark.asyncio
async def test_batch_deduplicates_queries_rows_and_merges_topics(monkeypatch):
    responses = [
        {"results": [row(1, topic=12), row(2)], "topics": {"12": "A"}, "total_results": 10},
        {"results": [row(2), row(3, topic=13)], "topics": {"13": "B"}, "total_results": 12},
    ]
    call = AsyncMock(side_effect=[json.dumps(value) for value in responses])
    monkeypatch.setattr(messages, "search_messages", call)
    result = json.loads(
        await compact.search_messages_batch(
            -1001234567890, ["first", "first", "second"], limit_per_query=2
        )
    )
    assert call.await_count == 2
    assert [r["id"] for r in result["results"]] == [1, 2, 3]
    assert result["results"][1]["matched_queries"] == ["q1", "q2"]
    assert len(result["authors"]) == 1
    assert result["topics"] == {"12": "A", "13": "B"}
    assert "total_results" not in result
    assert result["queries"]["q1"]["total_results"] == 10


@pytest.mark.asyncio
async def test_batch_reports_partial_failure(monkeypatch):
    monkeypatch.setattr(
        messages,
        "search_messages",
        AsyncMock(side_effect=[json.dumps({"results": [row(1)]}), "Error: denied"]),
    )
    result = json.loads(await compact.search_messages_batch(77, ["first", "second"]))
    assert result["partial_failure"]
    assert result["returned"] == 1 and "error" in result["queries"]["q2"]


@pytest.mark.asyncio
async def test_bad_parameters_and_budget_fail_before_api(monkeypatch):
    read = AsyncMock()
    monkeypatch.setattr(messages, "search_messages", read)
    with pytest.raises(ValueError):
        await compact.search_messages(77, "hello", limit=-1)
    with pytest.raises(ValueError):
        await compact.search_messages_batch(
            77, ["a", "b", "c"], max_output_chars=2000, preview_chars=2000
        )
    read.assert_not_awaited()
