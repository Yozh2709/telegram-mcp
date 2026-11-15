import json

import pytest

from telegram_mcp.message_output import MessageOutput, channel_base, parse_response

CHAT = -1001234567890


def record(mid, sender_id=77, **extra):
    return dict(
        id=mid,
        sender="Example User",
        sender_id=sender_id,
        username="example_user",
        chat_id=CHAT,
        chat_name="Example group",
        date="2026-11-01T12:00:00+00:00",
        message_url=f"https://t.me/c/1234567890/{mid}",
        text="hello",
        **extra,
    )


def render(records, **kwargs):
    return json.loads(MessageOutput(**kwargs).render({"results": records}))


def test_shared_legends_retain_stable_identity_and_link():
    result = render([record(1), record(2)])
    assert result["authors"] == {
        "u1": {"name": "Example User", "id": 77, "username": "example_user"}
    }
    assert result["chats"]["c1"]["url_base"] == "https://t.me/c/1234567890"
    assert [row["u"] for row in result["results"]] == ["u1", "u1"]
    assert result["results"][0]["date"].endswith("Z")
    assert "sender_id" not in result["results"][0]
    assert "message_url" not in result["results"][0]


def test_same_name_different_ids_and_unknown_senders_are_not_merged():
    a, b = record(1, 1), record(2, 2)
    c, d = record(3), record(4)
    for item in (c, d):
        item.pop("sender_id")
        item.pop("username")
        item["sender"] = "Unknown"
    result = render([a, b, c, d])
    assert len(result["authors"]) == 4


def test_empty_is_json_and_not_an_exception():
    for value in ("No messages found for this page.", "No pinned messages found in this chat."):
        assert parse_response(value) == {"results": []}
    result = render([])
    assert result["results"] == [] and result["authors"] == {} and result["chats"] == {}


def test_preview_does_not_hide_attachments_topics_or_hidden_links():
    row = record(
        1,
        media="document: exam-questions.docx",
        topic=12,
        reply_to=2,
        links=[{"text": "reference", "url": "https://example.com"}],
        custom_emojis=[{"emoji": "x", "id": "9007199254740999"}],
    )
    row["text"] = "A" * 1000
    result = render([row], preview_chars=80)
    output = result["results"][0]
    assert output["text"] == "A" * 80 + "…" and output["text_truncated"]
    for key in ("media", "topic", "reply_to", "links", "custom_emojis"):
        assert output[key] == row[key]


def test_context_parent_inside_window_is_not_duplicated_and_outside_uses_legends():
    parent, target = record(1), record(2, reply_to=1)
    target["replied_message"] = parent
    result = render([parent, target])
    assert "replied_message" not in result["results"][1]
    result = render([target])
    assert result["results"][0]["replied_message"]["u"] == "u1"


def test_details_preserves_full_fields_without_mutating_input():
    original = record(1)
    original["text"] = "A" * 2000
    result = render([original], details=True, preview_chars=80)
    assert result["results"][0] == original
    assert "authors" not in result
    assert len(original["text"]) == 2000


def test_large_metadata_fails_instead_of_dropping_a_global_page():
    row = record(1, links=[{"url": "https://example.com/" + "x" * 4000}])
    with pytest.raises(ValueError, match="SAME cursor/page"):
        render([row], max_output_chars=2000)


def test_limits_and_private_chat_links():
    assert channel_base(CHAT) == "https://t.me/c/1234567890"
    assert channel_base(CHAT, "example_group") == "https://t.me/example_group"
    assert channel_base(77, "example_user") is None
    assert channel_base(-777) is None
    assert MessageOutput().limit(100) == 100  # fitting uses actual response size
    assert MessageOutput(details=True).limit(100) == 100


@pytest.mark.parametrize(
    "kwargs", [{"preview_chars": 79}, {"max_output_chars": 1999}, {"details": 1}]
)
def test_invalid_options(kwargs):
    with pytest.raises(ValueError):
        MessageOutput(**kwargs)
