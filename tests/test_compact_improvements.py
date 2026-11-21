import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from telethon import types

from telegram_mcp.runtime import mcp
from telegram_mcp.tools import compact_messages as compact, messages


def row(mid, text="short", **extra):
    return dict(
        id=mid,
        sender_id=77,
        sender="Example",
        chat_id=-1001234567890,
        date="2026-11-01T12:00:00Z",
        text=text,
        **extra,
    )


@pytest.mark.asyncio
async def test_schema_publishes_bounds_and_channel_author_filter():
    tools = {tool.name: tool for tool in await mcp.list_tools()}
    for name in compact._DESCRIPTIONS:
        props = tools[name].inputSchema["properties"]
        assert props["preview_chars"]["minimum"] == 80
        assert props["max_output_chars"]["maximum"] == 24000
    batch = tools["search_messages_batch"].inputSchema["properties"]
    assert batch["limit_per_query"]["maximum"] == 20
    assert batch["queries"]["maxItems"] == 8
    assert "author_id" in batch
    assert "author_id" in tools["search_messages"].inputSchema["properties"]


@pytest.mark.asyncio
async def test_short_hundred_message_page_uses_the_budget(monkeypatch):
    read = AsyncMock(return_value=json.dumps({"results": [row(i) for i in range(100, 0, -1)]}))
    monkeypatch.setattr(messages, "search_messages", read)
    result = json.loads(
        await compact.search_messages(
            77, "term", limit=100, preview_chars=500, max_output_chars=24000
        )
    )
    assert result["returned"] == 100 and not result["limit_reduced"]
    assert result["next_offset_id"] == 1 and result["has_more"]
    assert read.await_args.kwargs["limit"] == 100


@pytest.mark.asyncio
async def test_size_based_pages_do_not_skip_any_message(monkeypatch):
    records = [row(i, "x" * 700) for i in range(30, 0, -1)]

    async def read(**kwargs):
        off = kwargs.get("offset_id", 100)
        return json.dumps({"results": [r for r in records if r["id"] < off][: kwargs["limit"]]})

    monkeypatch.setattr(messages, "search_messages", AsyncMock(side_effect=read))
    found, offset = [], 0
    for _ in range(30):
        text = await compact.search_messages(
            77, "term", limit=100, offset_id=offset, preview_chars=700, max_output_chars=3000
        )
        assert len(text) <= 3000
        result = json.loads(text)
        found.extend(r["id"] for r in result["results"])
        if not result["has_more"]:
            break
        assert result["next_offset_id"] != offset
        offset = result["next_offset_id"]
    assert found == list(range(30, 0, -1))


@pytest.mark.asyncio
async def test_numbered_page_continues_by_id_if_budget_splits_it(monkeypatch):
    records = [row(i, "x" * 700) for i in range(40, 0, -1)]

    async def read(**kwargs):
        offset = kwargs.get("offset_id", 100)
        return json.dumps(
            {"results": [r for r in records if r["id"] < offset][: kwargs["page_size"]]}
        )

    monkeypatch.setattr(messages, "get_messages", AsyncMock(side_effect=read))
    first = json.loads(
        await compact.get_messages(77, page_size=20, preview_chars=700, max_output_chars=3000)
    )
    second = json.loads(
        await compact.get_messages(
            77,
            page_size=20,
            offset_id=first["next_offset_id"],
            preview_chars=700,
            max_output_chars=3000,
        )
    )
    joined = [r["id"] for r in first["results"] + second["results"]]
    assert joined == list(range(40, 40 - len(joined), -1))


@pytest.mark.asyncio
async def test_context_keeps_full_requested_window_when_it_fits(monkeypatch):
    read = AsyncMock(
        return_value=json.dumps({"results": [row(i, is_target=i == 4) for i in range(1, 8)]})
    )
    monkeypatch.setattr(messages, "get_message_context", read)
    result = json.loads(
        await compact.get_message_context(
            77, 4, context_size=3, preview_chars=700, max_output_chars=7000
        )
    )
    assert result["returned"] == 7 and result["effective_context_size"] == 3
    assert result["before_returned"] == result["after_returned"] == 3
    assert not result["limit_reduced"]


@pytest.mark.asyncio
async def test_context_never_drops_target_for_large_neighbors(monkeypatch):
    records = [
        row(i, links=[{"url": "https://example.com/" + "x" * 800}], is_target=i == 4)
        for i in range(1, 8)
    ]
    monkeypatch.setattr(
        messages, "get_message_context", AsyncMock(return_value=json.dumps({"results": records}))
    )
    result = json.loads(
        await compact.get_message_context(77, 4, context_size=3, max_output_chars=2000)
    )
    assert result["limit_reduced"] and any(r["id"] == 4 for r in result["results"])


@pytest.mark.asyncio
async def test_batch_is_not_arbitrarily_divided_to_three_per_query(monkeypatch):
    async def read(**kwargs):
        base = int(kwargs["query"]) * 100
        assert kwargs["author_id"] == -1001234567890
        return json.dumps({"results": [row(base + i) for i in range(20)]})

    read_mock = AsyncMock(side_effect=read)
    monkeypatch.setattr(messages, "search_messages", read_mock)
    result = json.loads(
        await compact.search_messages_batch(
            77,
            ["1", "2", "3"],
            limit_per_query=20,
            preview_chars=1500,
            max_output_chars=24000,
            author_id=-1001234567890,
        )
    )
    assert result["returned"] == 60
    assert all(q["returned"] == 20 for q in result["queries"].values())
    assert not result["limit_reduced"]
    assert read_mock.await_count == 3


@pytest.mark.asyncio
async def test_tight_batch_preserves_per_query_continuations(monkeypatch):
    async def read(**kwargs):
        base = int(kwargs["query"]) * 100
        return json.dumps({"results": [row(base + i, "x" * 800) for i in range(10, 0, -1)]})

    monkeypatch.setattr(messages, "search_messages", AsyncMock(side_effect=read))
    text = await compact.search_messages_batch(
        77, ["1", "2"], limit_per_query=5, preview_chars=800, max_output_chars=3000
    )
    result = json.loads(text)
    assert len(text) <= 3000 and result["limit_reduced"]
    for qref, query in result["queries"].items():
        base = int(query["query"]) * 100
        count = query["returned"]
        assert query["has_more"]
        assert query["next_offset_id"] == (base + 11 - count if count else 0)
        ids = [r["id"] for r in result["results"] if qref in r["matched_queries"]]
        assert ids == list(range(base + 10, base + 10 - count, -1))


@pytest.mark.asyncio
@pytest.mark.parametrize("sender", [types.InputPeerUser(88, 9), types.InputPeerChannel(88, 9)])
async def test_author_filter_is_server_side_for_users_and_channels(monkeypatch, sender):
    cl = AsyncMock()
    entity = SimpleNamespace(id=77)
    monkeypatch.setattr(messages, "get_client", lambda account=None: cl)
    monkeypatch.setattr(messages, "resolve_entity", AsyncMock(return_value=entity))
    resolver = AsyncMock(return_value=sender)
    monkeypatch.setattr(messages, "resolve_input_entity", resolver)
    monkeypatch.setattr(messages.transcription, "prefetch_transcripts", AsyncMock())
    cl.get_messages.return_value = []
    await messages.search_messages(77, "term", author_id=-1001234567890)
    assert cl.get_messages.await_args.kwargs["from_user"] is sender
    resolver.assert_awaited_once_with(-1001234567890, cl)


@pytest.mark.asyncio
async def test_global_adaptive_refetch_uses_same_start_and_returns_no_skips(monkeypatch):
    records = [row(i, "x" * 700) for i in range(50)]

    async def read(**kwargs):
        start = (
            int(kwargs["cursor"])
            if kwargs.get("cursor")
            else kwargs.get("skip_override", (kwargs["page"] - 1) * kwargs["page_size"])
        )
        end = min(len(records), start + kwargs["page_size"])
        return json.dumps(
            {
                "results": records[start:end],
                "exhausted": end == len(records),
                "next_cursor": str(end) if end < len(records) else None,
            }
        )

    call = AsyncMock(side_effect=read)
    monkeypatch.setattr(messages, "search_global", call)
    first = json.loads(
        await compact.search_global("term", page_size=20, preview_chars=700, max_output_chars=3000)
    )
    second = json.loads(
        await compact.search_global(
            "term",
            page_size=20,
            cursor=first["next_cursor"],
            preview_chars=700,
            max_output_chars=3000,
        )
    )
    combined = [r["id"] for r in first["results"] + second["results"]]
    assert combined == list(range(len(combined)))
    numbered = json.loads(
        await compact.search_global(
            "term", page=3, page_size=20, preview_chars=700, max_output_chars=3000
        )
    )
    assert numbered["results"][0]["id"] == 40


@pytest.mark.asyncio
async def test_real_rate_limit_stops_unscheduled_batch_terms(monkeypatch):
    read = AsyncMock(
        side_effect=[
            json.dumps({"results": [row(1)]}),
            "Rate limit exceeded (FloodWait): wait 60 seconds",
        ]
    )
    monkeypatch.setattr(messages, "search_messages", read)
    result = json.loads(await compact.search_messages_batch(77, ["one", "two", "three"]))
    assert read.await_count == 2 and result["partial_failure"]
    assert "Not attempted" in result["queries"]["q3"]["error"]


@pytest.mark.asyncio
async def test_schema_mismatch_survives_batch_failure(monkeypatch):
    from telethon.errors.common import TypeNotFoundError

    resolve = AsyncMock(side_effect=TypeNotFoundError(0x12345678, b"raw-secret"))
    monkeypatch.setattr(messages, "get_client", lambda account=None: object())
    monkeypatch.setattr(messages, "resolve_entity", resolve)

    with pytest.raises(ValueError, match="MTProto schema mismatch") as error:
        await compact.search_messages_batch(77, ["one", "two", "three"])

    assert resolve.await_count == 1
    assert str(error.value).count("MTProto schema mismatch") == 1
    assert "raw-secret" not in str(error.value)
