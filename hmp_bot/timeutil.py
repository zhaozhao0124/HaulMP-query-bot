"""Timezone-aware parsing and Chinese formatting."""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

UTC = timezone.utc


def tzinfo(name: str):
    try:
        return ZoneInfo(name)
    except Exception:
        return timezone.utc


def parse_dt(value) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(value, UTC)
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    if not text or text.lower() in {"null", "none", "n/a", "-"}:
        return None
    text = text.replace("Z", "+00:00")
    # Some legacy sources use "07 Jan 2024 2:11 UTC".
    if text.endswith(" UTC"):
        try:
            return datetime.strptime(text, "%d %b %Y %H:%M UTC").replace(tzinfo=UTC)
        except ValueError:
            pass
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M:%S"):
            try:
                dt = datetime.strptime(text, fmt)
                break
            except ValueError:
                dt = None  # type: ignore[assignment]
        if dt is None:
            return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def local(dt: datetime | None, tz_name: str) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(tzinfo(tz_name))


def fmt_dt(dt: datetime | None, tz_name: str, *, with_time: bool = True, fallback: str = "暂无公开数据") -> str:
    value = local(dt, tz_name)
    if value is None:
        return fallback
    return value.strftime("%Y-%m-%d %H:%M" if with_time else "%Y-%m-%d")


def fmt_date(dt: datetime | None, tz_name: str, fallback: str = "暂无公开数据") -> str:
    return fmt_dt(dt, tz_name, with_time=False, fallback=fallback)


def relative(dt: datetime | None, tz_name: str) -> str:
    if dt is None:
        return ""
    now = datetime.now(tzinfo(tz_name))
    value = local(dt, tz_name)
    if value is None:
        return ""
    seconds = (now - value).total_seconds()
    if seconds < 0:
        return "刚刚"
    if seconds < 60:
        return "刚刚"
    if seconds < 3600:
        return f"{int(seconds // 60)} 分钟前"
    if seconds < 86400:
        return f"{int(seconds // 3600)} 小时前"
    if seconds < 86400 * 30:
        return f"{int(seconds // 86400)} 天前"
    if seconds < 86400 * 365:
        return f"{int(seconds // (86400 * 30))} 个月前"
    return f"{seconds / (86400 * 365):.1f} 年前"


def duration_text(hours: float | None) -> str:
    if hours is None:
        return "暂无公开数据"
    total_minutes = int(round(float(hours) * 60))
    if total_minutes < 60:
        return f"{total_minutes} 分钟"
    h, m = divmod(total_minutes, 60)
    if m == 0:
        return f"{h:,} 小时"
    return f"{h:,} 小时 {m} 分"


def km_text(km: float | None) -> str:
    if km is None:
        return "暂无公开数据"
    if km >= 1000:
        return f"{km:,.2f} km"
    return f"{km:,.1f} km"
