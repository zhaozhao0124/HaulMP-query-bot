"""OneBot v11 message parsing and the HaulMP query trigger."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

CQ_AT_RE = re.compile(r"\[CQ:at,qq=([^,\]]+)(?:,[^\]]*)?\]")
CQ_ANY_RE = re.compile(r"\[CQ:[^\]]+\]")


def _segments(message: Any) -> list[dict]:
    if isinstance(message, list):
        return [item for item in message if isinstance(item, dict)]
    if isinstance(message, str):
        out: list[dict] = []
        last = 0
        for match in CQ_AT_RE.finditer(message):
            if match.start() > last:
                out.append({"type": "text", "data": {"text": message[last : match.start()]}})
            out.append({"type": "at", "data": {"qq": match.group(1)}})
            last = match.end()
        if last < len(message):
            out.append({"type": "text", "data": {"text": message[last:]}})
        return out
    return []


@dataclass
class MessageEvent:
    self_id: str
    user_id: str
    message_type: str
    message_id: str = ""
    group_id: str = ""
    raw_message: str = ""
    message: list[dict] = field(default_factory=list)
    sender_name: str = ""
    to_me: bool = False
    time: int = 0

    @property
    def text(self) -> str:
        parts: list[str] = []
        for seg in self.message:
            if seg.get("type") != "text":
                continue
            data = seg.get("data") or {}
            value = data.get("text")
            if value:
                parts.append(str(value))
        value = "".join(parts)
        value = CQ_ANY_RE.sub("", value)
        return unicodedata.normalize("NFKC", value)

    @property
    def at_ids(self) -> list[str]:
        ids: list[str] = []
        for seg in self.message:
            if seg.get("type") != "at":
                continue
            data = seg.get("data") or {}
            qq = data.get("qq") or data.get("id")
            if qq is not None:
                ids.append(str(qq))
        for match in CQ_AT_RE.finditer(self.raw_message or ""):
            value = str(match.group(1))
            if value not in ids:
                ids.append(value)
        return ids

    def mentions(self, self_id: str) -> bool:
        if self.to_me:
            return True
        return str(self_id) in self.at_ids

    @property
    def is_group(self) -> bool:
        return self.message_type == "group" and bool(self.group_id)

    @property
    def is_private(self) -> bool:
        return self.message_type == "private"


def parse_event(payload: dict) -> MessageEvent | None:
    if not isinstance(payload, dict) or payload.get("post_type") != "message":
        return None
    sender = payload.get("sender") or {}
    return MessageEvent(
        self_id=str(payload.get("self_id") or ""),
        user_id=str(payload.get("user_id") or ""),
        message_type=str(payload.get("message_type") or ""),
        message_id=str(payload.get("message_id") or ""),
        group_id=str(payload.get("group_id") or ""),
        raw_message=str(payload.get("raw_message") or ""),
        message=_segments(payload.get("message")),
        sender_name=str(sender.get("card") or sender.get("nickname") or ""),
        to_me=bool(payload.get("to_me")),
        time=int(payload.get("time") or 0),
    )


def trigger_regex(words: list[str]) -> re.Pattern[str]:
    """Match a whole message: ``HMP查询 kyyz`` / ``HMP查询 玩家名称``.

    The key may be a handle, an HMP ID, or a display name (including spaces and
    Chinese characters).  There is no ``@`` requirement and the whole message
    must match, so normal group chat is not spammed.
    """
    cleaned = sorted({w for w in words if w}, key=len, reverse=True) or ["HMP查询"]
    alternation = "|".join(re.escape(w) for w in cleaned)
    return re.compile(
        rf"^\s*(?:{alternation})\s*[:：]?\s*([^\r\n]{{1,64}}?)\s*$",
        re.I,
    )


def parse_query(text: str, pattern: re.Pattern[str]) -> str | None:
    match = pattern.fullmatch((text or "").strip())
    if not match:
        return None
    return match.group(1).strip()


_SERVERS_COMMAND_RE = re.compile(r"^(?:HMP|HaulMP)\s*服务器\s*$", re.I)
_LOCATE_COMMAND_RE = re.compile(r"^(?:HMP|HaulMP)\s*定位\s*[:：]?\s*\+?\s*(.*?)\s*$", re.I)


def parse_command(text: str) -> tuple[str, str] | None:
    """Parse whole-message control commands.

    Supported forms (case-insensitive, optional spaces):
    ``HMP服务器`` and ``HMP定位 kyyz`` / ``HMP定位+kyyz`` / ``HMP定位kyyz``.
    Returns ``(kind, argument)`` or ``None`` when the message is not a command.
    """
    value = unicodedata.normalize("NFKC", (text or "").strip())
    if _SERVERS_COMMAND_RE.fullmatch(value):
        return "servers", ""
    match = _LOCATE_COMMAND_RE.fullmatch(value)
    if match:
        return "locate", match.group(1).strip()
    return None
