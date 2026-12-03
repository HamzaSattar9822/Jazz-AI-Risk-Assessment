"""Plain-text sanitization for user-supplied intake content (XSS hardening)."""

from __future__ import annotations

import html
import re

# Strip HTML/script tags before persistence; leftover brackets are removed.
_TAG_RE = re.compile(r"</?[^>]*>")
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def sanitize_plain_text(value: str | None, *, max_length: int = 8000) -> str:
    """Return user text safe for storage and plain-text rendering.

    - Decodes entities so encoded payloads are still cleaned
    - Strips HTML/script tags
    - Removes remaining < and > and control characters
    - Truncates to max_length
    """
    text = html.unescape(str(value or ""))
    text = _TAG_RE.sub("", text)
    text = text.replace("<", "").replace(">", "")
    text = _CTRL_RE.sub("", text)
    return text.strip()[:max_length]
