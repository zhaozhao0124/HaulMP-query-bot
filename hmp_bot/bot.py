"""QQ bot: listen for HaulMP query / server / location commands.

No @ mention is required.  The whole message must match the command, so normal
group chat does not trigger the bot.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import time
from datetime import datetime

from . import __version__
from .commands import render_menu, render_usage
from .config import Config
from .health import HealthServer
from .locations import location_zh
from .map_render import MapRenderError, render_player_map
from .models import PlayerNotFound
from .onebot.client import OneBotClient
from .onebot.protocol import MessageEvent, parse_command, parse_event, parse_query, trigger_regex
from .render import render_servers, render_text
from .service import ProfileService
from .timeutil import tzinfo

log = logging.getLogger(__name__)

USAGE = render_usage()


class HmpBot:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.service = ProfileService(cfg)
        self.pattern = trigger_regex(cfg.trigger_words)
        self.client = OneBotClient(cfg, self.on_event)
        self._cooldown: dict[tuple[str, str], float] = {}
        self._semaphore = asyncio.Semaphore(3)
        self._self_id = cfg.bot_qq
        self.usage_text = render_usage(cfg.trigger_words)
        self.menu_text = render_menu(cfg.trigger_words)
        self._started_at = datetime.now().astimezone()
        self._last_event_at: datetime | None = None
        self._health: HealthServer | None = None

    async def run(self) -> None:
        workers = [
            asyncio.create_task(self._presence_loop()),
            asyncio.create_task(self._mileage_loop()),
        ]
        if self.cfg.health_enabled:
            try:
                self._health = HealthServer(self.cfg.health_host, self.cfg.health_port, self.health_snapshot)
                self._health.start()
                log.info("健康检查: http://%s:%s/health", self._health.host, self._health.port)
            except OSError as exc:
                log.warning("健康检查端口启动失败: %s", exc)
                self._health = None
        try:
            await self.client.run()
        finally:
            for task in workers:
                task.cancel()
            await asyncio.gather(*workers, return_exceptions=True)
            if self._health:
                self._health.stop()
                self._health = None

    def health_snapshot(self) -> dict:
        """Return the current bot state for local health checks."""
        now = datetime.now().astimezone()
        return {
            "ok": self.client.connected,
            "status": "ok" if self.client.connected else "degraded",
            "service": "haulmp-query",
            "version": __version__,
            "onebot_connected": self.client.connected,
            "bot_qq": str(self.client.login.get("user_id") or self._self_id or ""),
            "started_at": self._started_at.isoformat(timespec="seconds"),
            "last_event_at": self._last_event_at.isoformat(timespec="seconds") if self._last_event_at else None,
            "uptime_seconds": int((now - self._started_at).total_seconds()),
        }

    async def _presence_loop(self) -> None:
        """Keep last-online timestamps current from the live game map."""
        interval = max(5.0, float(self.cfg.presence_poll_seconds))
        while True:
            try:
                if not await self.service.poll_game_presence():
                    log.debug("实时地图无可用快照，本次不更新游戏在线记录")
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("游戏在线状态轮询失败: %s", exc)
            await asyncio.sleep(interval)

    async def _refresh_mileage(self, label: str) -> None:
        try:
            updated = await self.service.refresh_daily_baselines()
            log.debug("%s：已刷新 %d 位玩家的总里程", label, updated)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("%s失败: %s", label, exc)

    async def _mileage_loop(self) -> None:
        """Refresh totals on start and capture baselines around midnight."""
        current_day = datetime.now(tzinfo(self.cfg.timezone)).date()
        await self._refresh_mileage("今日里程初始基线")
        after_start = datetime.now(tzinfo(self.cfg.timezone))
        pre_done_for = (
            current_day
            if after_start.hour == 23 and after_start.minute == 59 and after_start.second >= 25
            else None
        )
        while True:
            now = datetime.now(tzinfo(self.cfg.timezone))
            if now.date() != current_day:
                # Roll the day right after midnight.  The refresh before
                # midnight stored yesterday's last total as the new baseline.
                current_day = now.date()
                pre_done_for = None
                await self._refresh_mileage("今日里程跨日基线")
            elif now.hour == 23 and now.minute == 59 and now.second >= 25 and pre_done_for != current_day:
                # One snapshot close to midnight makes the next day's
                # baseline tight without polling every player all day.
                pre_done_for = current_day
                await self._refresh_mileage("今日里程零点前快照")
            await asyncio.sleep(10)

    def _take_cooldown(self, event: MessageEvent) -> bool:
        key = (event.group_id or "private", event.user_id)
        now = time.monotonic()
        if now - self._cooldown.get(key, 0.0) < self.cfg.cooldown_seconds:
            return False
        self._cooldown[key] = now
        if len(self._cooldown) > 5000:
            cutoff = now - 3600
            self._cooldown = {k: v for k, v in self._cooldown.items() if v > cutoff}
        return True

    async def on_event(self, payload: dict) -> None:
        event = parse_event(payload)
        if not event:
            return
        self._last_event_at = datetime.now().astimezone()
        if event.user_id and self._self_id and event.user_id == self._self_id:
            return
        if event.is_group and self.cfg.allow_groups and event.group_id not in self.cfg.allow_groups:
            return

        text = event.text.strip()
        command = parse_command(text)
        if command:
            kind, argument = command
            if kind == "menu":
                await self._handle_menu(event)
                return
            if kind == "locate" and not argument:
                await self._send_text(event, self.usage_text)
                return
            if not self._take_cooldown(event):
                return
            if kind == "servers":
                await self._handle_servers(event)
                return
            if kind == "locate":
                await self._handle_locate(event, argument)
                return

        key = parse_query(text, self.pattern)
        if key is None:
            # A bare trigger without a key gets a short usage hint.
            lowered = text.casefold()
            if any(word.casefold() == lowered for word in self.cfg.trigger_words):
                await self._send_text(event, self.usage_text)
            return
        if not self._take_cooldown(event):
            return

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

    async def _handle_menu(self, event: MessageEvent) -> None:
        await self._send_text(event, self.menu_text)

    async def _handle_servers(self, event: MessageEvent) -> None:
        try:
            servers = await self.service.list_servers()
        except Exception as exc:
            log.warning("HaulMP 服务器列表查询失败: %s", exc)
            await self._send_text(event, "服务器人数查询失败，HaulMP 暂时不可用，请稍后再试。")
            return
        await self._send_text(event, render_servers(servers, self.cfg.timezone))

    async def _handle_locate(self, event: MessageEvent, key: str) -> None:
        log.info("HaulMP 定位 %s (group=%s user=%s)", key, event.group_id or "-", event.user_id)
        try:
            async with self._semaphore:
                profile = await self.service.query(key, use_cache=False)
        except PlayerNotFound:
            await self._send_text(event, f"未找到 HaulMP 玩家：{key}\n请检查 HMP ID 或用户名。")
            return
        except Exception as exc:
            log.warning("HaulMP 定位 %s 失败: %s", key, exc)
            await self._send_text(event, "定位失败，HaulMP 暂时不可用，请稍后再试。")
            return

        if profile.game_online is None:
            await self._send_text(event, "游戏在线地图暂时不可用，请稍后再试。")
            return
        if profile.game_online is not True:
            await self._send_text(event, f"{profile.name} 当前不在游戏中在线，无法生成定位截图。")
            return
        if profile.game_x is None or profile.game_z is None:
            await self._send_text(
                event,
                f"{profile.name} 的游戏坐标暂时不可用，无法生成定位截图。",
            )
            return

        other_players = []
        try:
            other_players = await self.service.live_players_on_server(profile.server_name)
        except Exception as exc:
            log.debug("读取同服在线玩家失败: %s", exc)

        try:
            image = await asyncio.to_thread(render_player_map, profile, other_players)
        except MapRenderError as exc:
            log.warning("生成 %s 定位图失败: %s", profile.handle, exc)
            await self._send_text(
                event,
                f"{profile.name} 的定位图生成失败：{exc}",
            )
            return
        except Exception as exc:
            log.exception("生成 %s 定位图异常: %s", profile.handle, exc)
            await self._send_text(event, "定位图生成失败，请稍后再试。")
            return

        location = location_zh(profile.location_country, profile.location_city) or "未知位置"
        caption = "\n".join([
            "【HaulMP 玩家定位】",
            f"玩家：{profile.name}（@{profile.handle}）",
            f"服务器：{profile.server_name or '未知服务器'}",
            f"位置：{location}",
        ])
        await self._send_photo(event, caption, image)

    def _base_segments(self, event: MessageEvent) -> list[dict]:
        segments: list[dict] = []
        if self.cfg.quote_reply and event.message_id:
            segments.append({"type": "reply", "data": {"id": event.message_id}})
        return segments

    async def _send_message(self, event: MessageEvent, segments: list[dict]) -> None:
        if event.is_group:
            await self.client.send_group_msg(event.group_id, segments)
        else:
            await self.client.send_private_msg(event.user_id, segments)

    async def _send_text(self, event: MessageEvent, text: str) -> None:
        segments = self._base_segments(event)
        segments.append({"type": "text", "data": {"text": text}})
        try:
            await self._send_message(event, segments)
        except Exception as exc:
            log.warning("发送文字失败: %s", exc)

    async def _send_photo(self, event: MessageEvent, caption: str, image: bytes) -> None:
        encoded = base64.b64encode(image).decode("ascii")
        segments = self._base_segments(event)
        segments.append({"type": "text", "data": {"text": caption}})
        segments.append({"type": "image", "data": {"file": f"base64://{encoded}"}})
        try:
            await self._send_message(event, segments)
        except Exception as exc:
            log.warning("发送定位截图失败: %s", exc)
            await self._send_text(event, caption)
