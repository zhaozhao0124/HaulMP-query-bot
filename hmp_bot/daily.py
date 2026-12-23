"""Estimate today's mileage from observed HaulMP total mileage.

HaulMP's public profile has no today field, so this keeps a tiny per-player
baseline on disk:

* first observation of a day: today = 0
* later observations the same day: today = current_total - baseline
* if the player was last seen yesterday: baseline = yesterday's last total,
  which captures the mileage driven since that observation.

This is an observation-based estimate, not a full telemetry record.  If the
bot did not see the player near midnight, a small part of the day can be
missing or counted at the start of the day.
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta
from pathlib import Path

from .timeutil import tzinfo

log = logging.getLogger(__name__)


class DailyMileage:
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
            log.debug("保存每日里程失败: %s", exc)

    def update(self, handle: str, total_km: float | None, *, today: date | None = None) -> float:
        if total_km is None:
            return 0.0
        today = today or datetime.now(tzinfo(self.tz_name)).date()
        today_text = today.isoformat()
        yesterday_text = (today - timedelta(days=1)).isoformat()
        key = (handle or "").lower()
        record = self.data.get(key)

        if record and record.get("date") == today_text:
            baseline = float(record.get("baseline", total_km))
        elif record and record.get("date") == yesterday_text:
            # Use yesterday's last observed total, so mileage since that
            # observation is included in today's number.
            baseline = float(record.get("last_total", total_km))
        else:
            # No recent baseline: start counting from now.
            baseline = float(total_km)

        baseline = min(baseline, float(total_km))
        today_km = max(0.0, float(total_km) - baseline)
        self.data[key] = {
            "date": today_text,
            "baseline": baseline,
            "last_total": float(total_km),
            "last_at": datetime.now(tzinfo(self.tz_name)).isoformat(),
        }
        if len(self.data) > 100000:
            self.data = dict(list(self.data.items())[-80000:])
        self._save()
        return today_km
