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

Chat pages and context windows are now sized from the actual serialized JSON,
including legends and continuation metadata. Short messages can fill the whole
requested limit: there is no fixed conservative division of the character
budget. Chat pages return the largest fitting prefix and resume from its last
message ID. Context keeps the target and the nearest surrounding messages,
starting with the full requested window. Read `effective_limit`,
`before_returned`, `after_returned` and `limit_reduced` for what was returned.
If even one target's metadata cannot fit, the tool returns an error; it never
advances past unseen records.

## Continuation and empty results

- Chat search/history/list readers: pass `next_offset_id` back as `offset_id`.
- Global search: pass `next_cursor` back as `cursor`, with `page=1`, until
  `exhausted=true`. A policy-filtered empty page can still have a next cursor.
- Numbered history: use `next_offset_id` as `offset_id`, with `page=1`. This is
  also safe when only part of the numbered page fits the character budget.
- Pinned messages: pass `next_offset` back as `offset`.

Global search first tries the requested size. If it does not fit, it estimates
a smaller page from the actual response and refetches from the same starting
cursor (at most four attempts). It returns a cursor only for the complete page
actually emitted. Numbered global pages keep their original starting position
during refetches. Account/query binding and restart-safe global cursors remain.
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

The batch fetches the requested limit for each term and fills the shared budget
in round-robin order, measuring actual JSON size. Each query's continuation
points after its last emitted occurrence, including duplicate messages shared
with other queries. A query whose first result does not fit keeps the original
offset instead of skipping that result. The batch still performs one ordinary
search per unique term and respects account/privacy/flood controls. After a
rate-limit response it does not schedule the remaining terms.

## Sender filtering and local pacing

`search_messages`, `search_messages_batch` and `list_messages` accept `author_id`:
a numeric user ID, username, or marked channel ID from `authors`. Filtering is
sent to Telegram as `from_user`, so other authors' messages need not be scanned
locally. A channel ID includes posts made **as that channel**, not proof of which
human administrator pressed send.

Interactive compact reads wait through short local FloodGate pacing instead
of returning an immediate failure. A deferral is queued only if it will end
within the first 20 seconds of the MCP call; this deadline is shared by all
terms in a batch and includes time already spent on requests. Waiting is cancellable. Longer
deferrals, breaker suspensions and actual FloodWait replies remain explicit;
no rate guard is disabled and genuine server refusals are not auto-retried.
Legacy Python calls and mutation tools retain their previous behavior.

All new controls expose their ranges in JSON Schema, including
`limit_per_query <= 20`, message `limit <= 100`, previews 80–2000 and output
budgets 2000–24000.

## Finding chats without a dialog dump

`search_chats(query)` searches the account's own dialogs by title, full name or
username, ignoring case/punctuation. It does not search private contacts as if
they were public channels, or transliterate names. Try the known Latin username
when a spoken/transliterated name is ambiguous.

`list_chats` now returns compact IDs/names/types and optional unread/mute flags.
Both tools support `offset`, `scan_limit` (1–1000, default 200), `limit` (1–200)
and `max_output_chars`. The scan is bounded to 5000 raw dialog positions; pass
`next_offset` with the same query/filters. A filtered empty page can have
`has_more=true`; it does not establish absence. The offset implementation may
re-read the dialog prefix for subsequent pages; it does not claim one RPC per
deep page. Chat access policy is applied before emitting any names/IDs.
No per-chat lookups occur by default. `with_about=true` explicitly requests
description lookups for collected candidates; `details=true` retains full
metadata instead of compact projection.

Restart the MCP server after updating, then refresh/reconnect the client so it
learns the new parameters and `search_messages_batch` tool.
