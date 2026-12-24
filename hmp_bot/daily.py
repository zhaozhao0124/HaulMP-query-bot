"""Estimate today's mileage from the profile's cumulative HaulMP total.

HaulMP's public profile exposes only the cumulative total (``member.km``), not
a today field.  A background task refreshes known players' totals periodically
and wakes shortly after local midnight, so the day-start total is recorded
automatically instead of requiring a player to query before they start driving.

* a record for today keeps its baseline; today = current total - baseline
* the first observation after midnight uses yesterday's last total as the new
  baseline (precise when the bot was running near midnight)
* with no recent record at all, the first observation starts today's baseline
  at the current total

The result is a total-mileage delta (all km counted by HaulMP since the
baseline), not just the ``km`` field of completed jobs.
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

    def update(
        self,
        handle: str,
        total_km: float | None,
        *,
        today: date | None = None,
        at: datetime | None = None,
    ) -> float:
        if total_km is None:
            return 0.0
        now = at or datetime.now(tzinfo(self.tz_name))
        if now.tzinfo is None:
            now = now.replace(tzinfo=tzinfo(self.tz_name))
        now = now.astimezone(tzinfo(self.tz_name))
        today = today or now.date()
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
            "last_at": now.isoformat(),
        }
        if len(self.data) > 100000:
            self.data = dict(list(self.data.items())[-80000:])
        self._save()
        return today_km
