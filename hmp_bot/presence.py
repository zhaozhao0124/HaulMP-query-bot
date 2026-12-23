"""Track the last time a player was actually seen in game.

HaulMP's forum ``lastSeen`` is forum activity, not game activity.  The live map
only gives the current state, so the bot records the last moment it observed
``game_online == true`` and uses that for "上次在线".
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

from .timeutil import parse_dt, tzinfo

log = logging.getLogger(__name__)


class GamePresence:
    def __init__(self, path: Path, tz_name: str = "Asia/Shanghai"):
        self.path = path
        self.tz_name = tz_name
        self.data: dict[str, dict] = self._load()

    def _load(self) -> dict[str, dict]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            return {str(k).lower(): v for k, v in raw.items() if isinstance(v, dict)}
        except Exception:
            return {}

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                json.dumps(self.data, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        except Exception as exc:
            log.debug("保存游戏在线记录失败: %s", exc)

    def update(self, handle: str, game_online: bool | None) -> datetime | None:
        key = (handle or "").lower()
        record = self.data.get(key, {})
        now = datetime.now(tzinfo(self.tz_name))
        if game_online is True:
            record["last_online"] = now.isoformat()
            record["last_seen"] = now.isoformat()
            self.data[key] = record
            if len(self.data) > 100000:
                self.data = dict(list(self.data.items())[-80000:])
            self._save()
            return now
        # Do not overwrite a known game timestamp when the map is unavailable
        # or the player is offline.
        return parse_dt(record.get("last_online"))
