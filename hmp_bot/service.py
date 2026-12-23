"""HaulMP-only profile service with a small HMP-ID -> handle cache."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path

from .config import Config
from .daily import DailyMileage
from .models import HaulMpProfile, PlayerNotFound
from .presence import GamePresence
from .providers import HaulMpProvider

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
            profile.last_online = self.presence.update(profile.handle, profile.game_online)
            if profile.player_no is not None:
                key_text = str(profile.player_no)
                if self._id_map.get(key_text) != profile.handle:
                    self._id_map[key_text] = profile.handle
                    self._save_id_map()
            self._cache[cache_key] = (time.monotonic() + self.cfg.cache_ttl, profile)
            return profile
