"""Track game-only online presence from the HaulMP live map.

HaulMP's forum ``lastSeen`` / ``lastActive`` fields reflect forum activity,
and the VTC ``lastDrive`` is not a game-session timestamp.  The live map only
exposes the players who are online right now, so the bot polls it in the
background and stores the last poll time at which each normalized in-game name
was still present.  An offline player's stored time is therefore the last
confirmed moment they were seen in game, accurate to one polling interval.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Iterable

from .names import name_key
from .timeutil import parse_dt, tzinfo

log = logging.getLogger(__name__)

_FILE_VERSION = 2
_MAX_PLAYERS = 100_000
_KEEP_PLAYERS = 80_000


class GamePresence:
    def __init__(self, path: Path, tz_name: str = "Asia/Shanghai"):
        self.path = path
        self.tz_name = tz_name
        self._last_seen: dict[str, datetime] = self._load()

    def _load(self) -> dict[str, datetime]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {}
        # Old versions stored per-handle values that were only refreshed when
        # the bot happened to be queried. Those values are incomplete by
        # design, so start fresh and let the live-map poller build trustworthy
        # timestamps from actual game presence.
        if not isinstance(raw, dict) or raw.get("version") != _FILE_VERSION:
            return {}
        entries = raw.get("last_seen")
        if not isinstance(entries, dict):
            return {}
        result: dict[str, datetime] = {}
        for key, value in entries.items():
            parsed = parse_dt(value)
            if key and isinstance(parsed, datetime):
                result[str(key)] = parsed
        return result

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "version": _FILE_VERSION,
                "last_seen": {key: value.isoformat() for key, value in self._last_seen.items()},
            }
            temp = self.path.with_name(self.path.name + ".tmp")
            temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            temp.replace(self.path)
        except Exception as exc:
            log.debug("保存游戏在线记录失败: %s", exc)

    def _at(self, at: datetime | None) -> datetime:
        value = at or datetime.now(tzinfo(self.tz_name))
        if value.tzinfo is None:
            value = value.replace(tzinfo=tzinfo(self.tz_name))
        return value

    def _trim(self) -> None:
        if len(self._last_seen) > _MAX_PLAYERS:
            newest = sorted(self._last_seen.items(), key=lambda item: item[1], reverse=True)[:_KEEP_PLAYERS]
            self._last_seen = dict(newest)

    def record_online_names(self, names: Iterable[str], *, at: datetime | None = None) -> int:
        """Update last-seen for every in-game name in one live-map snapshot."""
        seen_at = self._at(at)
        count = 0
        for raw in names:
            key = name_key(str(raw or ""))
            if not key:
                continue
            self._last_seen[key] = seen_at
            count += 1
        if count:
            self._trim()
            self._save()
        return count

    def mark_online(self, *names: str, at: datetime | None = None) -> datetime:
        """Record that a profile is currently online in game."""
        seen_at = self._at(at)
        changed = False
        for raw in names:
            key = name_key(raw)
            if key:
                self._last_seen[key] = seen_at
                changed = True
        if changed:
            self._save()
        return seen_at

    def last_online_for(self, *names: str) -> datetime | None:
        """Return the last live-map observation for any of a profile's names."""
        hits: list[datetime] = []
        for raw in names:
            key = name_key(raw)
            if key and key in self._last_seen:
                hits.append(self._last_seen[key])
        return max(hits) if hits else None
