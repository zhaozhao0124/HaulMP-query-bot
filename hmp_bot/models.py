"""HaulMP-only domain model."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass
class HaulMpProfile:
    handle: str
    name: str = ""
    player_no: int | None = None
    avatar_url: str = ""
    country: str = ""
    register_time: datetime | None = None
    group_name: str = ""
    roles: list[str] = field(default_factory=list)

    company_name: str = ""
    company_tag: str = ""
    vtc_role: str = ""

    km: float | None = None
    today_km: float | None = None
    hours: float | None = None
    deliveries: int = 0
    last_online: datetime | None = None
    game_online: bool | None = None
    server_name: str = ""
    game_x: float | None = None
    game_z: float | None = None
    location_city: str = ""
    location_country: str = ""

    banned: bool = False
    ban_reason: str = ""
    supporter: int = 0

    sources: list[str] = field(default_factory=lambda: ["HaulMP"])

    @property
    def register_days(self) -> int | None:
        if not self.register_time:
            return None
        now = datetime.now(timezone.utc)
        start = self.register_time
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        return max(0, (now - start).days)

    @property
    def hmp_id(self) -> str:
        return str(self.player_no) if self.player_no is not None else self.handle


class PlayerNotFound(Exception):
    pass


@dataclass(frozen=True)
class ServerInfo:
    id: str
    name: str
    online: bool
    players: int


class ProviderError(Exception):
    pass
