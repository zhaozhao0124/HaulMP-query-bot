"""Plain-text HaulMP output (no avatar, no emoji, no Markdown)."""

from __future__ import annotations

from ..locations import location_zh
from ..models import HaulMpProfile
from ..timeutil import fmt_dt, relative


def _value(value, fallback: str = "未知") -> str:
    text = str(value or "").strip()
    return text if text else fallback


def _km(value: float | None) -> str:
    if value is None:
        return "暂无公开数据"
    if float(value).is_integer():
        return f"{value:,.0f} km"
    return f"{value:,.2f} km"


def _game_status(profile: HaulMpProfile) -> str:
    if profile.game_online is True:
        return "游戏在线"
    if profile.game_online is False:
        return "游戏离线"
    return "游戏状态暂无公开数据"


def _location(profile: HaulMpProfile) -> str:
    if profile.game_online is not True:
        return "未找到玩家位置"
    name = location_zh(profile.location_country, profile.location_city)
    return name or "未找到玩家位置"


def _server(profile: HaulMpProfile) -> str:
    if profile.game_online is not True:
        return "未找到玩家服务器"
    return profile.server_name or "未知服务器"


def render_text(profile: HaulMpProfile, tz_name: str = "Asia/Shanghai") -> str:
    days = f"{profile.register_days:,} 天" if profile.register_days is not None else "未知"
    company = profile.company_name or "未加入车队"
    if profile.company_tag:
        company = f"{company} [{profile.company_tag}]"

    register = fmt_dt(profile.register_time, tz_name)
    if register != "暂无公开数据":
        register = f"{register}（{days}）"

    last_seen = relative(profile.last_online, tz_name) or "暂无公开数据"
    # HaulMP's public profile has no "today" field.  The operator explicitly
    # wants 0 km rather than a missing-data marker for this line.
    today_km = profile.today_km if profile.today_km is not None else 0.0
    hours = f"{profile.hours:g} h" if profile.hours is not None else "暂无公开数据"
    driving = f"{profile.deliveries} 单 · {hours}" if profile.deliveries or profile.hours is not None else "暂无公开数据"

    ban_line = f"🚫是否封禁：{'是' if profile.banned else '否'}"
    lines = [
        "【HaulMP 玩家查询】",
        "━━━━━━━━━━━━",
        f"🆔HMP ID：{_value(profile.hmp_id)}",
        f"🤓玩家名称：{_value(profile.name, '未知玩家')}",
        f"😈玩家用户名：@{_value(profile.handle)}",
        f"🗓注册日期：{register}",
        f"⚔️所属分组：{_value(profile.group_name, '玩家')}",
        f"🚛所属车队：{company}",
        f"🏁总里程：{_km(profile.km)}",
        f"🏁今日里程：{_km(today_km)}",
        ban_line,
        "🚫历史封禁：—",
        f"🟢在线状态：{_game_status(profile)}",
        f"🟢在线状态：{'论坛在线' if profile.online else '论坛离线'}",
        f"🛜当前所在服务器：{_server(profile)}",
        f"🚻当前位置：{_location(profile)}",
        f"📶上次在线：{last_seen}",
        f"✈️运输单数/驾驶时长：{driving}",
        "━━━━━━━━━━━━",
        "数据来源：HaulMP",
    ]
    if profile.banned and profile.ban_reason:
        lines.insert(lines.index(ban_line) + 1, f"🚫封禁原因：{profile.ban_reason}")
    return "\n".join(lines)
