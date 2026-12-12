"""Turn Gmail's raw message format into plain Python values.

Gmail returns each email as a tree of "parts" (MIME). A typical email looks like:

    multipart/mixed
    ├── multipart/alternative
    │   ├── text/plain   <- the same message as plain text
    │   └── text/html    <- the same message with formatting
    └── application/pdf  <- an attachment (filename set, no inline data)

Each part's content is base64url-encoded in `part["body"]["data"]`.

This module has no Google imports and makes no network calls, so every
function here can be tested with small hand-written dictionaries.
"""

import base64
import html
import re
from datetime import datetime, timezone


def decode_base64url(data: str) -> str:
    """Decode Gmail's base64url text. Gmail sometimes drops the `=` padding, so add it back."""
    padded = data + "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(padded).decode("utf-8", errors="replace")


def find_part(part: dict, mime_type: str) -> str | None:
    """Search the part tree (depth-first) for the first non-attachment part of `mime_type`.

    Returns its decoded text, or None if there is no such part.
    """
    is_attachment = bool(part.get("filename"))
    data = part.get("body", {}).get("data")
    if part.get("mimeType") == mime_type and data and not is_attachment:
        return decode_base64url(data)

    for child in part.get("parts", []):
        found = find_part(child, mime_type)
        if found is not None:
            return found
    return None


def html_to_text(raw_html: str) -> str:
    """Very small HTML-to-text converter: good enough to feed an LLM, not a browser."""
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", raw_html)  # drop code and CSS
    text = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h[1-6])>", "\n", text)  # keep line breaks
    text = re.sub(r"<[^>]+>", " ", text)  # remove every other tag
    text = html.unescape(text)  # &amp; -> &, &nbsp; -> space, ...
    text = re.sub(r"[ \t\r\f\v\xa0]+", " ", text)  # squash runs of spaces
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)  # at most one empty line in a row
    return text.strip()


def extract_body(payload: dict) -> str:
    """Return the readable body of an email: plain text if available, otherwise cleaned HTML."""
    plain = find_part(payload, "text/plain")
    if plain and plain.strip():
        return plain.strip()

    rich = find_part(payload, "text/html")
    if rich:
        return html_to_text(rich)
    return ""


def internal_date_to_iso(internal_date_ms: str) -> str:
    """Gmail's `internalDate` is milliseconds since 1970 (UTC), as a string. Make it readable."""
    moment = datetime.fromtimestamp(int(internal_date_ms) / 1000, tz=timezone.utc)
    return moment.isoformat(timespec="seconds")
