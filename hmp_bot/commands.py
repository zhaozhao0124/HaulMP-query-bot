"""Single source of truth for HaulMP bot commands.

Add a CommandSpec below when a new bot feature gets its own command: the
command name appears in the generated menu automatically, and a compiled
``pattern`` lets ``parse_command`` dispatch it as well.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable

DEFAULT_QUERY_WORDS = ("HMP查询", "HaulMP查询")

_SERVERS_RE = re.compile(r"^(?:HMP|HaulMP)\s*服务器\s*$", re.I)
_LOCATE_RE = re.compile(r"^(?:HMP|HaulMP)\s*定位\s*[:：]?\s*\+?\s*(.*?)\s*$", re.I)
_MENU_RE = re.compile(r"^HMP\s*菜单\s*$", re.I)


@dataclass(frozen=True)
class CommandSpec:
    """A bot command and the example used by the incomplete-command hint."""

    key: str
    command: str
    example: str
    pattern: re.Pattern[str] | None = field(default=None, repr=False, compare=False)
    takes_argument: bool = False


COMMANDS: tuple[CommandSpec, ...] = (
    CommandSpec("query", "HMP查询", "HMP查询 kyyz"),
    CommandSpec("servers", "HMP服务器", "HMP服务器", pattern=_SERVERS_RE),
    CommandSpec(
        "locate",
        "HMP定位",
        "HMP定位 kyyz",
        pattern=_LOCATE_RE,
        takes_argument=True,
    ),
    CommandSpec("menu", "HMP菜单", "HMP菜单", pattern=_MENU_RE),
)


def _clean_triggers(words: Iterable[str] | None) -> tuple[str, ...]:
    cleaned = tuple(dict.fromkeys(word.strip() for word in (words or DEFAULT_QUERY_WORDS) if str(word).strip()))
    return cleaned or DEFAULT_QUERY_WORDS


def _query_example(words: tuple[str, ...]) -> str:
    return f"{words[0]} kyyz"


def render_menu(trigger_words: Iterable[str] | None = None) -> str:
    """Build a plain command-name menu from ``COMMANDS``."""
    words = _clean_triggers(trigger_words)
    lines = ["【HaulMP 查询机器人 · 指令菜单】", *words]
    for spec in COMMANDS:
        if spec.key != "query":
            lines.append(spec.command)
    return "\n".join(lines)


def render_usage(trigger_words: Iterable[str] | None = None) -> str:
    """Short usage hint shown for an incomplete command."""
    words = _clean_triggers(trigger_words)
    lines = ["用法："]
    for spec in COMMANDS:
        lines.append(_query_example(words) if spec.key == "query" else spec.example)
    return "\n".join(lines)
