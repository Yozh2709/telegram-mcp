"""Compact message responses. Formatting never performs Telegram requests."""

from copy import deepcopy
import json


class OutputBudgetExceeded(ValueError):
    """No continuation may be advanced when even one record cannot be rendered."""


def fit_prefix(count, render):
    """Largest fitting prefix. Plain message pages grow monotonically in size."""
    try:
        return count, render(count)
    except OutputBudgetExceeded:
        if count <= 1:
            raise
    low, high, best = 1, count - 1, None
    while low <= high:
        middle = (low + high) // 2
        try:
            value = render(middle)
            best = (middle, value)
            low = middle + 1
        except OutputBudgetExceeded:
            high = middle - 1
    if best is None:
        return 1, render(1)
    return best


def dumps(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def channel_base(chat_id, username=None, domain="t.me"):
    """Only channels/supergroups have message permalinks, never private/basic chats."""
    if not isinstance(chat_id, int) or isinstance(chat_id, bool) or chat_id > -(10**12):
        return None
    if isinstance(username, str) and username and username.lstrip("@").replace("_", "").isalnum():
        return f"https://{domain}/{username.lstrip('@')}"
    return f"https://{domain}/c/{-chat_id - 10**12}"


def parse_response(value):
    if isinstance(value, dict):
        return deepcopy(value)
    try:
        parsed = json.loads(value)
        if isinstance(parsed, dict) and isinstance(parsed.get("results"), list):
            return parsed
    except (ValueError, TypeError):
        pass
    if isinstance(value, str) and value.startswith(
        ("No messages found", "No pinned messages found")
    ):
        return {"results": []}
    raise ValueError(
        value if isinstance(value, str) else "Message reader returned an invalid response"
    )


class MessageOutput:
    def __init__(self, details=False, preview_chars=240, max_output_chars=8000):
        if type(details) is not bool:
            raise ValueError("details must be a boolean")
        if type(preview_chars) is not int or not 80 <= preview_chars <= 2000:
            raise ValueError("preview_chars must be between 80 and 2000")
        if type(max_output_chars) is not int or not 2000 <= max_output_chars <= 24000:
            raise ValueError("max_output_chars must be between 2000 and 24000")
        self.details, self.preview, self.budget = details, preview_chars, max_output_chars

    def limit(self, requested):
        if type(requested) is not int or not 1 <= requested <= 100:
            raise ValueError("limit/page_size must be between 1 and 100")
        return requested

    def render_fixed(self, payload, **metadata):
        data = deepcopy(payload)
        data.update(metadata)
        data["returned"] = len(data["results"])
        result = data if self.details else self._compact(data, self.preview)
        encoded = dumps(result)
        if not self.details and len(encoded) > self.budget:
            raise OutputBudgetExceeded("Message response exceeds max_output_chars")
        return encoded

    def render(self, payload, **metadata):
        data = deepcopy(payload)
        data.update(metadata)
        data["returned"] = len(data["results"])
        if self.details:
            return dumps(data)
        for preview in dict.fromkeys((self.preview, max(80, self.preview // 2), 80)):
            result = self._compact(data, preview)
            if len(dumps(result)) <= self.budget:
                return dumps(result)
        raise OutputBudgetExceeded(
            "Message metadata exceeds max_output_chars. Retry the SAME cursor/page with a smaller "
            "limit/page_size/context_size or a larger budget. No continuation was advanced. "
            "details=true returns full legacy data without compact output limits."
        )

    def _compact(self, data, preview):
        records = data["results"]
        authors, chats, author_keys, chat_keys = {}, {}, {}, {}
        output = {
            k: deepcopy(v)
            for k, v in data.items()
            if k
            not in (
                "results",
                "chat_id",
                "chat_name",
                "chat_username",
                "url_base",
            )
        }
        if isinstance(output.get("topics"), dict):
            used_topics = {str(record["topic"]) for record in records if record.get("topic")}
            output["topics"] = {
                key: title for key, title in output["topics"].items() if str(key) in used_topics
            }
            if not output["topics"]:
                output.pop("topics")
        known = {(r.get("chat_id", data.get("chat_id")), r.get("id")) for r in records}

        def row(record, fallback_chat=None, nested=False):
            cid = record.get(
                "chat_id", fallback_chat if fallback_chat is not None else data.get("chat_id")
            )
            if cid not in chat_keys:
                ref = f"c{len(chats) + 1}"
                chat_keys[cid] = ref
                info = {"id": cid}
                for field, value in (
                    ("name", record.get("chat_name", data.get("chat_name"))),
                    ("username", record.get("chat_username", data.get("chat_username"))),
                ):
                    if value:
                        info[field] = value
                url = record.get("message_url")
                base = data.get("url_base") or (
                    url.rsplit("/", 1)[0] if isinstance(url, str) else None
                )
                if base:
                    info["url_base"] = base
                chats[ref] = info
            cref = chat_keys[cid]
            sid, username = record.get("sender_id"), record.get("username")
            # Names alone never establish that two anonymous authors are the same user.
            akey = (
                ("id", sid)
                if sid is not None
                else ("username", username) if username else ("unknown", cid, record.get("id"))
            )
            if akey not in author_keys:
                ref = f"u{len(authors) + 1}"
                author_keys[akey] = ref
                info = {"name": record.get("sender", "Unknown")}
                if sid is not None:
                    info["id"] = sid
                if username:
                    info["username"] = username
                authors[ref] = info
            out = {"id": record.get("id"), "u": author_keys[akey], "c": cref}
            if record.get("date"):
                out["date"] = str(record["date"]).replace("+00:00", "Z")
            for field, value in record.items():
                if field in (
                    "id",
                    "sender",
                    "sender_id",
                    "username",
                    "chat_id",
                    "chat_name",
                    "chat_username",
                    "message_url",
                    "date",
                ):
                    continue
                if field == "link_urls" and record.get("links"):
                    represented = {
                        link.get("url") for link in record["links"] if isinstance(link, dict)
                    }
                    if all(url in represented for url in value):
                        continue  # already represented by links
                if (
                    field in ("text", "transcript")
                    and isinstance(value, str)
                    and len(value) > preview
                ):
                    out[field] = value[:preview] + "…"
                    out[field + "_truncated"] = True
                elif field == "replied_message" and isinstance(value, dict):
                    if not nested and (cid, value.get("id")) not in known:
                        out[field] = row(value, cid, True)
                    # A parent already present in results is accessible by reply_to.
                else:
                    out[field] = value
            return out

        output.update(format="compact", preview_chars=preview, authors=authors, chats=chats)
        output["results"] = [row(record) for record in records]
        output["output_limited"] = preview < self.preview
        return output
