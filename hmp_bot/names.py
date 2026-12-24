"""Normalize in-game / forum player names for live-map matching."""

from __future__ import annotations

import re
import unicodedata

_TAG_RE = re.compile(r"^(\[[^\]]+\]\s*)+")


def name_key(value: str) -> str:
    """Build a tolerant comparison key for a player name.

    Leading ``[TAG]`` prefixes, letter case, accents and punctuation are
    ignored.  The same function is used for profile names and live-map names.
    """
    text = _TAG_RE.sub("", str(value or "")).casefold()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", text)
