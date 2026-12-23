"""QQ bot: listen for ``HMP查询 <handle>`` and reply with plain text.

No @ mention is required.  The whole message must match the command, so normal
group chat does not trigger the bot.
"""

from __future__ import annotations

import asyncio
import logging
import time

from .config import Config
from .models import PlayerNotFound
from .onebot.client import OneBotClient
from .onebot.protocol import MessageEvent, parse_event, parse_query, trigger_regex
from .render import render_text
from .service import ProfileService

log = logging.getLogger(__name__)

USAGE = "用法：HMP查询 kyyz\n例如：HMP查询 kyyz"


class HmpBot:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.service = ProfileService(cfg)
        self.pattern = trigger_regex(cfg.trigger_words)
        self.client = OneBotClient(cfg, self.on_event)
        self._cooldown: dict[tuple[str, str], float] = {}
        self._semaphore = asyncio.Semaphore(3)
        self._self_id = cfg.bot_qq

    async def run(self) -> None:
        await self.client.run()

    async def on_event(self, payload: dict) -> None:
        event = parse_event(payload)
        if not event:
            return
        if event.user_id and self._self_id and event.user_id == self._self_id:
            return
        if event.is_group and self.cfg.allow_groups and event.group_id not in self.cfg.allow_groups:
            return

        text = event.text.strip()
        key = parse_query(text, self.pattern)
        if key is None:
            # A bare trigger without a key gets a short usage hint.
            lowered = text.casefold()
            if any(word.casefold() == lowered for word in self.cfg.trigger_words):
                await self._send_text(event, USAGE)
            return

        cooldown_key = (event.group_id or "private", event.user_id)
        now = time.monotonic()
        if now - self._cooldown.get(cooldown_key, 0.0) < self.cfg.cooldown_seconds:
            return
        self._cooldown[cooldown_key] = now
        if len(self._cooldown) > 5000:
            cutoff = now - 3600
            self._cooldown = {k: v for k, v in self._cooldown.items() if v > cutoff}

        log.info("HaulMP 查询 %s (group=%s user=%s)", key, event.group_id or "-", event.user_id)
        started = time.monotonic()
        try:
            async with self._semaphore:
                profile = await self.service.query(key, use_cache=False)
        except PlayerNotFound:
            await self._send_text(event, f"未找到 HaulMP 玩家：{key}\n请检查 HMP ID 或用户名。")
            return
        except Exception as exc:
            log.warning("HaulMP 查询 %s 失败: %s", key, exc)
            await self._send_text(event, "查询失败，HaulMP 暂时不可用，请稍后再试。")
            return

        log.info("HaulMP 查询 %s 完成，耗时 %.2fs", key, time.monotonic() - started)
        await self._send_text(event, render_text(profile, self.cfg.timezone))

    def _base_segments(self, event: MessageEvent) -> list[dict]:
        segments: list[dict] = []
        if self.cfg.quote_reply and event.message_id:
            segments.append({"type": "reply", "data": {"id": event.message_id}})
        return segments

    async def _send_text(self, event: MessageEvent, text: str) -> None:
        segments = self._base_segments(event)
        segments.append({"type": "text", "data": {"text": text}})
        try:
            if event.is_group:
                await self.client.send_group_msg(event.group_id, segments)
            else:
                await self.client.send_private_msg(event.user_id, segments)
        except Exception as exc:
            log.warning("发送文字失败: %s", exc)
