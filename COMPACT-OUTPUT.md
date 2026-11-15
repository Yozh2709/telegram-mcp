# Compact message output

The interactive MCP readers use compact JSON by default: `search_messages`,
`search_global`, `search_messages_batch`, `get_history`, `get_messages`,
`list_messages`, `get_message_context` and `get_pinned_messages`.
The underlying Python readers and integration/event APIs keep their complete
records.

```json
{
  "format": "compact",
  "authors": {"u1": {"id": 77, "name": "Example User", "username": "example_user"}},
  "chats": {"c1": {"id": -1001234567890, "name": "Example group", "url_base": "https://t.me/c/1234567890"}},
  "results": [
    {"id": 123, "u": "u1", "c": "c1", "date": "2026-11-01T12:00:00Z", "text": "Example message"}
  ],
  "returned": 1,
  "has_more": false,
  "next_offset_id": null
}
```

Names, usernames and sender/chat IDs appear once per response. `u1` and `c1`
are local references, not permanent user IDs. Resolve them through `authors`
and `chats` from the same response. Two different users with the same display
name are never merged. Unknown authors are not assumed to be the same person.

Build a message link as `chats[row.c].url_base + '/' + row.id`, when a base is
available. It is computed from already available chat metadata without an
extra Telegram request. Private and basic chats have no message permalink.
The URL domain still follows `TELEGRAM_LINK_DOMAIN`.

## Output controls

- `preview_chars`: 80–2000 characters of each text/transcript; default 240
  (800 in context, 160 in batch search). Truncated fields carry
  `text_truncated` or `transcript_truncated`.
- `max_output_chars`: 2000–24000 characters for the complete JSON response;
  default 8000 (12000 in context and batch).
- `details=true`: full legacy fields and text, without compact preview or
  character limits. Use deliberately when a complete record is needed.

Attachment labels and filenames, real reply IDs, forum topics, forward origin,
inline/hidden links, rich media IDs, custom emoji IDs, polls and other message
metadata are retained. A replied-to message already present in the context
is referenced through `reply_to` instead of duplicating its full contents.
Sender/chat legend construction performs no member/profile lookups.

The character budget can reduce the requested limit before data is fetched.
Read `effective_limit`, `effective_page_size` or `effective_context_size` and
`limit_reduced`. Preview text may be shortened further to fit. If even the
metadata cannot fit, the tool returns an error asking for a smaller page or
a larger budget; it does not silently discard rows and advance a cursor.

## Continuation and empty results

- Chat search/history/list readers: pass `next_offset_id` back as `offset_id`.
- Global search: pass `next_cursor` back as `cursor`, with `page=1`, until
  `exhausted=true`. A policy-filtered empty page can still have a next cursor.
- Numbered history: use `next_page` with the same budget/preview/page_size.
- Pinned messages: pass `next_offset` back as `offset`.

Global pages are budgeted before the MTProto request, so the existing cursor
covers exactly the fetched page. No records are dropped after cursor
advancement. Account/query binding and restart-safe global cursors are retained.
Successful empty responses always contain JSON with `results: []`, including
`details=true`; callers never need to parse `No messages found…` as JSON.

## Batch search

`search_messages_batch(chat_id, queries, limit_per_query=5)` accepts 1–8 unique
non-empty terms, each up to 200 characters. `limit_per_query` is 1–20. It shares
one author/chat legend and character budget, deduplicates by chat/message ID,
and adds `matched_queries: ["q1", "q2"]` to each result. The `queries` map has
the term, returned count, `has_more`, `next_offset_id` and `total_results` when
the original response supplies it. Query totals overlap and must not be summed.
Duplicate terms are sent once. A query failure is explicit in the map and sets
`partial_failure`; if all queries fail, the batch is an error.

The batch still performs one ordinary search per unique term and respects the
existing account/privacy/flood controls. It reduces repeated data and agent
calls, not Telegram's actual request accounting.

Restart the MCP server after updating, then refresh/reconnect the client so it
learns the new parameters and `search_messages_batch` tool.
