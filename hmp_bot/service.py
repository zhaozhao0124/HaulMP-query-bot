"""HaulMP-only profile service with a small HMP-ID -> handle cache."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime
from pathlib import Path

from .config import Config
from .daily import DailyMileage
from .models import HaulMpProfile, PlayerNotFound, ServerInfo
from .presence import GamePresence
from .providers import HaulMpProvider
from .timeutil import tzinfo

log = logging.getLogger(__name__)


class ProfileService:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.provider = HaulMpProvider(timeout=cfg.request_timeout)
        self._cache: dict[str, tuple[float, HaulMpProfile]] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._semaphore = asyncio.Semaphore(4)
        self._id_map_path: Path = cfg.data_dir / "hmp_ids.json"
        self._id_map: dict[str, str] = self._load_id_map()
        self.daily = DailyMileage(cfg.data_dir / "daily_km.json", cfg.timezone)
        self.presence = GamePresence(cfg.data_dir / "game_presence.json", cfg.timezone)

    def _load_id_map(self) -> dict[str, str]:
        try:
            data = json.loads(self._id_map_path.read_text(encoding="utf-8"))
            return {str(k): str(v) for k, v in data.items() if str(k).strip() and str(v).strip()}
        except Exception:
            return {}

    def _save_id_map(self) -> None:
        try:
            self._id_map_path.parent.mkdir(parents=True, exist_ok=True)
            self._id_map_path.write_text(
                json.dumps(self._id_map, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        except Exception as exc:
            log.debug("保存 HMP ID 映射失败: %s", exc)

    def _prune_cache(self) -> None:
        """Keep the in-memory profile cache bounded on busy servers."""
        if len(self._cache) < 500:
            return
        now = time.monotonic()
        self._cache = {k: v for k, v in self._cache.items() if v[0] > now}
        if len(self._cache) > 1000:
            newest = sorted(self._cache.items(), key=lambda item: item[1][0], reverse=True)[:800]
            self._cache = dict(newest)
        if len(self._locks) > 2000:
            self._locks = {k: v for k, v in self._locks.items() if v.locked()}
        if len(self._id_map) > 100000:
            self._id_map = dict(list(self._id_map.items())[-80000:])
            self._save_id_map()

    @staticmethod
    def normalize_key(key: str) -> str:
        return (key or "").strip().lstrip("@").lower()

    def known_handles(self) -> list[str]:
        """Players the bot has seen, used for the automatic mileage baseline."""
        preferred: dict[str, str] = {}

        def add(raw: str) -> None:
            handle = str(raw or "").strip().lstrip("@")
            if handle:
                preferred.setdefault(handle.casefold(), handle)

        for handle in self._id_map.values():
            add(handle)
        for handle in self.daily.data:
            add(handle)
        return list(preferred.values())

    async def refresh_daily_baselines(self, *, at: datetime | None = None) -> int:
        """Read fresh totals for known players so today's delta needs no query."""
        handles = self.known_handles()
        if not handles:
            return 0
        stamp = at or datetime.now(tzinfo(self.cfg.timezone))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=tzinfo(self.cfg.timezone))
        gate = asyncio.Semaphore(2)
        updated = 0

        async def one(handle: str) -> None:
            nonlocal updated
            async with gate:
                try:
                    result = await self.provider.fetch_total_km(handle)
                except Exception as exc:
                    log.debug("刷新今日里程基线失败 %s: %s", handle, exc)
                    return
            if not result:
                return
            canonical, km = result
            # Use the batch start time so a slow pre-midnight refresh still
            # records the old day's last_total for every handle.
            self.daily.update(canonical, km, at=stamp)
            updated += 1

        await asyncio.gather(*(one(handle) for handle in handles))
        return updated

    async def poll_game_presence(self) -> bool:
        """Record every player currently shown by the live map as game-online."""
        snapshot = await self.provider.live_snapshot(force=True)
        if snapshot is None:
            return False
        rows, _complete = snapshot
        self.presence.record_online_names(str(player.get("name") or "") for _, player in rows)
        return True

    async def list_servers(self) -> list[ServerInfo]:
        """Official HaulMP server names, online state and player counts."""
        return await self.provider.fetch_servers()

    async def live_players_on_server(self, server_name: str) -> list[dict]:
        """All players currently on one server, for the location-card dots."""
        snapshot = await self.provider.live_snapshot()
        if snapshot is None:
            return []
        rows, _complete = snapshot
        return [player for server, player in rows if server == server_name]

    async def query(self, key: str, *, use_cache: bool = True) -> HaulMpProfile:
        self._prune_cache()
        raw = (key or "").strip().lstrip("@")
        if not raw or len(raw) > 64:
            raise PlayerNotFound(str(key))
        cache_key = raw.lower()
        now = time.monotonic()
        if use_cache:
            hit = self._cache.get(cache_key)
            if hit and hit[0] > now:
                return hit[1]

        lookup = self._id_map.get(raw, raw) if raw.isdigit() else raw
        lock = self._locks.setdefault(cache_key, asyncio.Lock())
        async with lock:
            if use_cache:
                hit = self._cache.get(cache_key)
                if hit and hit[0] > time.monotonic():
                    return hit[1]
            async with self._semaphore:
                profile = await self.provider.fetch(lookup)
            profile.today_km = self.daily.update(profile.handle, profile.km)
            if profile.game_online is True:
                profile.last_online = self.presence.mark_online(profile.name, profile.handle)
            else:
                profile.last_online = self.presence.last_online_for(profile.name, profile.handle)
            if profile.player_no is not None:
                key_text = str(profile.player_no)
                if self._id_map.get(key_text) != profile.handle:
                    self._id_map[key_text] = profile.handle
                    self._save_id_map()
            self._cache[cache_key] = (time.monotonic() + self.cfg.cache_ttl, profile)
            return profile
