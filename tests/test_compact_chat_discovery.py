import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from telethon import types

from telegram_mcp.tools import chats, compact_chats


def dialog(index, name):
    entity = types.Channel(
        id=1000 + index,
        title=name,
        username=f"group_{index}",
        photo=types.ChatPhotoEmpty(),
        date=None,
        megagroup=True,
    )
    return SimpleNamespace(entity=entity, unread_count=0, archived=False, dialog=None)


@pytest.fixture
def install(monkeypatch):
    def setup(dialogs):
        class Client:
            async def get_dialogs(self, limit, archived=None):
                return dialogs[:limit]

            async def __call__(self, request):
                raise AssertionError("No per-chat detail requests expected")

        cl = Client()
        monkeypatch.setattr(chats, "get_client", lambda account=None: cl)
        monkeypatch.setattr(chats, "ensure_connected", AsyncMock())
        monkeypatch.setattr(chats, "is_chat_allowlist_enabled", lambda: False)
        monkeypatch.setattr(chats, "is_chat_blocklist_enabled", lambda: False)
        return cl

    return setup


@pytest.mark.asyncio
async def test_name_search_matches_case_and_punctuation_without_contact_lookup(install):
    install([dialog(1, "Other"), dialog(2, "Dan_Ya Team")])
    value = json.loads(await compact_chats.search_chats("dan.ya"))
    assert len(value["results"]) == 1
    assert value["results"][0]["name"] == "Dan_Ya Team"
    assert value["search_complete"]


@pytest.mark.asyncio
async def test_empty_bounded_pass_has_a_continuation(install):
    install([dialog(i, "Wanted" if i == 3 else "Other") for i in range(5)])
    first = json.loads(await compact_chats.search_chats("wanted", scan_limit=2))
    assert first["results"] == [] and first["has_more"] and not first["search_complete"]
    second = json.loads(
        await compact_chats.search_chats("wanted", scan_limit=2, offset=first["next_offset"])
    )
    assert len(second["results"]) == 1


@pytest.mark.asyncio
async def test_policy_is_applied_before_exposing_names(install, monkeypatch):
    dialogs = [dialog(1, "Wanted blocked"), dialog(2, "Wanted allowed")]
    install(dialogs)
    hidden = chats.get_marked_id(dialogs[0].entity)
    monkeypatch.setattr(chats, "is_chat_blocklist_enabled", lambda: True)
    monkeypatch.setattr(chats, "is_chat_allowed", lambda cid, entity=None: cid != hidden)
    result = await compact_chats.search_chats("wanted")
    assert "blocked" not in result
    assert json.loads(result)["returned"] == 1


@pytest.mark.asyncio
async def test_budgeted_chat_pages_have_no_gaps_or_internal_fields(install):
    dialogs = [dialog(i, "Example group " + "x" * 120 + str(i)) for i in range(30)]
    install(dialogs)
    found, offset = [], 0
    for _ in range(30):
        text = await compact_chats.list_chats(limit=100, offset=offset, max_output_chars=2000)
        assert len(text) <= 2000 and "_resume_after" not in text and "_scan_next" not in text
        page = json.loads(text)
        found.extend(r["chat_id"] for r in page["results"])
        if not page["has_more"]:
            break
        assert page["next_offset"] > offset
        offset = page["next_offset"]
    assert found == [chats.get_marked_id(d.entity) for d in dialogs]


@pytest.mark.asyncio
async def test_unread_and_type_filters_are_preserved(install):
    dialogs = [dialog(1, "Read"), dialog(2, "Unread")]
    dialogs[1].unread_count = 2
    install(dialogs)
    page = json.loads(await compact_chats.list_chats(unread_only=True, chat_type="group"))
    assert [row["name"] for row in page["results"]] == ["Unread"]
