"""HaulMP forum profile + VTC roster provider.

Only HaulMP data is used.  No TruckersMP / TMP / WoT calls are made.
"""

from __future__ import annotations

import asyncio
import re
import time
import unicodedata
from urllib.parse import quote

from ..http import HttpError, aget_json, aget_text
from ..models import HaulMpProfile, PlayerNotFound, ProviderError
from ..timeutil import parse_dt

FORUM = "https://forum.haulmp.com/api/forum"
VTC = "https://vtc.haulmp.com/api"
LIVE = "https://map.haulmp.com/api/live"
TAG_RE = re.compile(r"^(\[[^\]]+\]\s*)+")

ROLE_ZH = {
    "director": "董事",
    "project manager": "项目管理",
    "community manager": "社区经理",
    "senior community manager": "社区经理",
    "community moderation manager": "社区管理主管",
    "lead community": "社区主管",
    "lead admin": "管理主管",
    "game moderation manager": "游戏管理主管",
    "senior game moderator": "高级游戏管理员",
    "game moderator": "游戏管理员",
    "game moderation trainer": "游戏管理教官",
    "forum moderator": "论坛版主",
    "event planner": "活动策划",
    "event team": "活动团队",
    "media": "媒体组",
    "translator": "翻译组",
    "member": "玩家",
    "driver": "司机",
    "company director": "公司董事",
    "company owner": "公司老板",
    "manager": "经理",
}


def _zh(value: str) -> str:
    key = " ".join((value or "").replace("_", " ").split()).strip().lower()
    return ROLE_ZH.get(key, value or "玩家")


def _name_key(value: str) -> str:
    """Normalize a player name for tolerant in-game/forum matching."""
    text = TAG_RE.sub("", str(value or "")).casefold()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", text)


class HaulMpProvider:
    name = "HaulMP"

    def __init__(self, timeout: float = 9.0):
        self.timeout = timeout
        self._live_at = 0.0
        self._live_rows: list[tuple[str, dict]] | None = None
        self._raw_cache: dict[str, dict] = {}
        self._geo_cache: dict[tuple[int, int], tuple[str, str, float]] = {}

    async def fetch(self, key: str) -> HaulMpProfile:
        key = (key or "").strip().lstrip("@")
        if not key:
            raise PlayerNotFound("empty")
        # The raw cache is only a duplicate-request guard within one fetch.
        # It must not survive to the next query, otherwise total mileage and
        # today's delta would stay stale.
        self._raw_cache.clear()
        member = await self._profile(key)
        if not member and key.isdigit():
            handle = await self._handle_by_id(key)
            if handle:
                member = await self._profile(handle)
        if not member and not key.isdigit():
            member = await self._resolve_by_name(key)
        if not member:
            raise PlayerNotFound(key)

        # A member returned by the search endpoint lacks playerNo/company/
        # driving; always reload the full profile by handle.
        handle = str(member.get("handle") or "").strip()
        if handle:
            full = await self._profile(handle)
            if full:
                member = full

        company = member.get("company") or {}
        profile = HaulMpProfile(
            handle=str(member.get("handle") or key),
            name=str(member.get("displayName") or member.get("handle") or key),
            player_no=member.get("playerNo"),
            avatar_url=str(member.get("avatar") or ""),
            country=str(member.get("country") or ""),
            register_time=parse_dt(member.get("memberSince")),
            roles=[],
            company_name=str(company.get("name") or ""),
            company_tag=str(company.get("tag") or ""),
            km=float(member["km"]) if member.get("km") is not None else None,
            deliveries=int(member.get("deliveries") or 0),
            # Do not use forum lastSeen here; GamePresence fills the game time.
            last_online=None,
            online=bool(member.get("online")),
            supporter=int(member.get("supporter") or 0),
        )

        driving = member.get("driving") or {}
        if isinstance(driving, dict) and driving.get("hours") is not None:
            try:
                profile.hours = float(driving["hours"])
            except (TypeError, ValueError):
                pass

        suspended = member.get("suspended")
        if suspended == "ban":
            profile.banned = True
            profile.ban_reason = "HaulMP 论坛封禁"
        elif suspended == "mute":
            # A forum mute is not a ban; keep the ban status false.
            profile.banned = False
        elif suspended:
            profile.banned = True
            profile.ban_reason = str(suspended)

        data = await self._raw_profile(profile.handle)
        roles = []
        if isinstance(data, dict):
            for role in data.get("memberRoles") or []:
                if role and role not in roles:
                    roles.append(str(role))
        if member.get("role") and member["role"] not in roles:
            roles.append(str(member["role"]))
        profile.roles = roles

        role_name = str(member.get("roleName") or "").strip()
        if role_name:
            profile.group_name = _zh(role_name)
        elif roles:
            profile.group_name = _zh(roles[0])
        elif member.get("admin"):
            profile.group_name = "管理团队"
        else:
            profile.group_name = "玩家"

        jobs = []
        if company.get("slug"):
            jobs.append(self._fill_vtc(profile, str(company["slug"])))

        async def fill_game():
            await self._fill_game(profile)

        jobs.append(fill_game())
        await asyncio.gather(*jobs, return_exceptions=True)
        return profile

    async def _fill_game(self, profile: HaulMpProfile) -> None:
        """Match the name on all HaulMP servers and resolve its position."""
        now = time.monotonic()
        if self._live_rows is None or now - self._live_at > 10:
            async def one(server: str, query: str):
                data = await aget_json(
                    LIVE + query,
                    timeout=min(self.timeout, 7.0),
                    headers={"Accept": "application/json"},
                )
                players = data.get("players") if isinstance(data, dict) else None
                return server, [p for p in players if isinstance(p, dict)] if isinstance(players, list) else []

            results = await asyncio.gather(
                one("Europe 1", ""),
                one("Traffic 1", "?server=traffic"),
                one("Events", "?server=events"),
                return_exceptions=True,
            )
            rows: list[tuple[str, dict]] = []
            any_ok = False
            for result in results:
                if isinstance(result, Exception):
                    continue
                any_ok = True
                server, players = result
                rows.extend((server, player) for player in players)
            if not any_ok:
                profile.game_online = None
                return
            self._live_rows = rows
            self._live_at = now

        targets = {
            _name_key(profile.name),
            _name_key(profile.handle),
        }
        targets = {target for target in targets if target and not target.isdigit()}
        # Exact normalized match only.  Fuzzy matching caused false "online"
        # results when two players had similar names.
        for server, player in self._live_rows:
            name = str(player.get("name") or "").strip()
            if not name:
                continue
            if _name_key(name) in targets:
                profile.game_online = True
                profile.server_name = server
                city, country = await self._resolve_city(player.get("x"), player.get("z"))
                profile.location_city = city
                profile.location_country = country
                return
        profile.game_online = False

    async def _resolve_city(self, x, z) -> tuple[str, str]:
        try:
            fx, fz = float(x), float(z)
        except (TypeError, ValueError):
            return "", ""
        key = (round(fx / 50), round(fz / 50))
        hit = self._geo_cache.get(key)
        if hit and time.monotonic() - hit[2] < 3600:
            return hit[0], hit[1]
        try:
            data = await aget_json(
                f"https://api.truckyapp.com/v2/map/ets2/resolve?x={fx:.1f}&y={fz:.1f}",
                timeout=min(self.timeout, 5.0),
                headers={"Accept": "application/json"},
            )
            response = data.get("response") if isinstance(data, dict) else None
            poi = response.get("poi") if isinstance(response, dict) else None
            if isinstance(poi, dict):
                city = str(poi.get("realName") or "").strip()
                country = str(poi.get("country") or "").strip()
                self._geo_cache[key] = (city, country, time.monotonic())
                return city, country
        except Exception:
            pass
        return "", ""

    async def _profile(self, key: str) -> dict | None:
        cached = self._raw_cache.get(key.lower())
        if cached:
            return cached.get("member")
        try:
            data = await aget_json(
                f"{FORUM}/u/{quote(key, safe='')}",
                timeout=self.timeout,
                headers={"Accept": "application/json"},
            )
        except HttpError as exc:
            if exc.status in (400, 404):
                return None
            raise ProviderError(f"HaulMP 请求失败: {exc}") from exc
        if isinstance(data, dict) and isinstance(data.get("member"), dict):
            self._raw_cache[str(data["member"].get("handle") or key).lower()] = data
            return data["member"]
        return None

    async def _raw_profile(self, handle: str) -> dict | None:
        cached = self._raw_cache.get(handle.lower())
        if cached:
            return cached
        try:
            data = await aget_json(
                f"{FORUM}/u/{quote(handle, safe='')}",
                timeout=self.timeout,
                headers={"Accept": "application/json"},
            )
        except Exception:
            return None
        if isinstance(data, dict):
            self._raw_cache[handle.lower()] = data
            return data
        return None

    async def _handle_by_id(self, player_no: str) -> str:
        """Resolve a numeric HaulMP ID via the public /id/{n} profile page."""
        try:
            page = await aget_text(
                f"https://forum.haulmp.com/id/{quote(player_no, safe='')}",
                timeout=self.timeout,
                headers={"Accept": "text/html"},
            )
        except Exception:
            return ""
        patterns = [
            r'<link rel="canonical" href="https://forum\.haulmp\.com/u/([^"/]+)"',
            r'<meta property="og:url" content="https://forum\.haulmp\.com/u/([^"/]+)"',
            r'"alternateName":"([^"]+)"',
        ]
        for pattern in patterns:
            match = re.search(pattern, page, re.I)
            if match:
                return match.group(1).strip()
        return ""

    async def _resolve_by_name(self, key: str) -> dict | None:
        try:
            data = await aget_json(
                f"{FORUM}/members?q={quote(key, safe='')}",
                timeout=self.timeout,
                headers={"Accept": "application/json"},
            )
        except Exception:
            return None
        members = data.get("members") if isinstance(data, dict) else None
        if not isinstance(members, list):
            return None
        target = key.casefold().strip()
        target_key = _name_key(key)
        partial = []
        for member in members:
            if not isinstance(member, dict):
                continue
            handle = str(member.get("handle") or "")
            display = str(member.get("displayName") or "")
            if handle.casefold() == target or display.casefold() == target:
                return member
            display_key = _name_key(display)
            if target_key and display_key == target_key:
                return member
            if len(target_key) >= 5 and (target_key in display_key or display_key in target_key):
                partial.append(member)
        if len(partial) == 1:
            return partial[0]
        return None

    async def _fill_vtc(self, profile: HaulMpProfile, slug: str) -> None:
        try:
            data = await aget_json(
                f"{VTC}/public/company/{quote(slug, safe='')}",
                timeout=self.timeout,
                headers={"Accept": "application/json"},
            )
        except Exception:
            return
        roster = data.get("roster") if isinstance(data, dict) else None
        if not isinstance(roster, list):
            return
        for row in roster:
            driver = row.get("driver") if isinstance(row, dict) else None
            if not isinstance(driver, dict):
                continue
            if str(driver.get("handle") or "").lower() != profile.handle.lower():
                continue
            profile.vtc_role = _zh(str(row.get("role") or ""))
            if profile.km is None and row.get("kmTotal") is not None:
                profile.km = float(row["kmTotal"])
            if profile.last_online is None and row.get("lastDrive"):
                profile.last_online = parse_dt(row["lastDrive"])
            return
