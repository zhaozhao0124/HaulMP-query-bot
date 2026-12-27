"""Single source of truth for HaulMP bot commands.

Add a CommandSpec below when a new bot feature gets its own command: the
command appears in the generated menu and usage text automatically, and a
compiled ``pattern`` lets ``parse_command`` dispatch it as well.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable

DEFAULT_QUERY_WORDS = ("HMP查询", "HaulMP查询")

_SERVERS_RE = re.compile(r"^(?:HMP|HaulMP)\s*服务器\s*$", re.I)
_LOCATE_RE = re.compile(r"^(?:HMP|HaulMP)\s*定位\s*[:：]?\s*\+?\s*(.*?)\s*$", re.I)
_MENU_RE = re.compile(r"^(?:(?:HMP|HaulMP)\s*)?(?:菜单|菜單|帮助|幫助|指令)\s*$", re.I)


@dataclass(frozen=True)
class CommandSpec:
    """A user-facing bot command and its help text."""

    key: str
    title: str
    usage: str
    description: str
    example: str
    pattern: re.Pattern[str] | None = field(default=None, repr=False, compare=False)
    takes_argument: bool = False


COMMANDS: tuple[CommandSpec, ...] = (
    CommandSpec(
        "query",
        "玩家查询",
        "HMP查询 玩家名或 HMP ID",
        "查询 HaulMP 玩家资料、游戏在线状态和里程",
        "HMP查询 kyyz",
    ),
    CommandSpec(
        "servers",
        "服务器人数",
        "HMP服务器",
        "查看 HaulMP 各服务器名称和当前在线人数",
        "HMP服务器",
        pattern=_SERVERS_RE,
    ),
    CommandSpec(
        "locate",
        "玩家定位",
        "HMP定位 玩家名（也支持 HMP定位+玩家名）",
        "生成玩家当前位置的地图截图，需玩家当前在游戏中在线",
        "HMP定位 kyyz",
        pattern=_LOCATE_RE,
        takes_argument=True,
    ),
    CommandSpec(
        "menu",
        "指令菜单",
        "菜单",
        "查看所有可用指令",
        "菜单",
        pattern=_MENU_RE,
    ),
)


def _clean_triggers(words: Iterable[str] | None) -> tuple[str, ...]:
    cleaned = tuple(dict.fromkeys(word.strip() for word in (words or DEFAULT_QUERY_WORDS) if str(word).strip()))
    return cleaned or DEFAULT_QUERY_WORDS


def _query_usage(words: tuple[str, ...]) -> str:
    return f"{' / '.join(words)} 玩家名或 HMP ID"


def _query_example(words: tuple[str, ...]) -> str:
    return f"{words[0]} kyyz"


def render_menu(trigger_words: Iterable[str] | None = None) -> str:
    """Build the complete instruction menu from ``COMMANDS``."""
    words = _clean_triggers(trigger_words)
    lines = ["【HaulMP 查询机器人 · 指令菜单】", "━━━━━━━━━━━━"]
    for index, spec in enumerate(COMMANDS, 1):
        usage = _query_usage(words) if spec.key == "query" else spec.usage
        lines.extend([
            f"{index}. {spec.title}",
            f"   用法：{usage}",
            f"   说明：{spec.description}",
        ])
    lines.extend(["━━━━━━━━━━━━", "无需 @ 机器人；整条消息需要匹配指令。"])
    return "\n".join(lines)


def render_usage(trigger_words: Iterable[str] | None = None) -> str:
    """Short usage hint shown for an incomplete command."""
    words = _clean_triggers(trigger_words)
    lines = ["用法："]
    for spec in COMMANDS:
        lines.append(_query_example(words) if spec.key == "query" else spec.example)
    return "\n".join(lines)
