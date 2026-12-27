"""Environment configuration with a tiny ``.env`` reader (no extra deps)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        # Real environment variables always win.
        os.environ.setdefault(key, value)


def _bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on", "是"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)).strip())
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)).strip())
    except ValueError:
        return default


def _csv(name: str) -> list[str]:
    value = os.getenv(name, "")
    return [x.strip() for x in value.replace("，", ",").split(",") if x.strip()]


@dataclass
class Config:
    ws_url: str = "ws://127.0.0.1:3001"
    access_token: str = ""
    bot_qq: str = ""
    trigger_words: list[str] = field(default_factory=lambda: ["HMP查询", "HaulMP查询"])
    allow_groups: set[str] = field(default_factory=set)
    cooldown_seconds: float = 8.0
    cache_ttl: float = 300.0
    presence_poll_seconds: float = 30.0
    request_timeout: float = 9.0
    data_dir: Path = Path("data")
    server_api_key: str = ""
    timezone: str = "Asia/Shanghai"
    quote_reply: bool = True
    health_enabled: bool = True
    health_host: str = "127.0.0.1"
    health_port: int = 8090
    log_level: str = "INFO"
    user_agent: str = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    )

    @classmethod
    def load(cls, env_file: str | Path = ".env") -> "Config":
        load_dotenv(Path(env_file))
        cfg = cls(
            ws_url=os.getenv("ONEBOT_WS_URL", "ws://127.0.0.1:3001").strip(),
            access_token=os.getenv("ONEBOT_ACCESS_TOKEN", "").strip(),
            bot_qq=os.getenv("BOT_QQ", "").strip(),
            trigger_words=_csv("TRIGGER_WORDS") or ["HMP查询", "HaulMP查询"],
            allow_groups=set(_csv("ALLOW_GROUPS")),
            cooldown_seconds=_float("COOLDOWN_SECONDS", 8.0),
            cache_ttl=_float("CACHE_TTL", 300.0),
            presence_poll_seconds=max(5.0, _float("PRESENCE_POLL_SECONDS", 30.0)),
            request_timeout=_float("REQUEST_TIMEOUT", 9.0),
            data_dir=Path(os.getenv("DATA_DIR", "data")),
            server_api_key=os.getenv("SERVER_API_KEY", "").strip(),
            timezone=os.getenv("TZ", "Asia/Shanghai").strip() or "Asia/Shanghai",
            quote_reply=_bool("QUOTE_REPLY", True),
            health_enabled=_bool("HEALTH_ENABLED", True),
            health_host=os.getenv("HEALTH_HOST", "127.0.0.1").strip() or "127.0.0.1",
            health_port=_int("HEALTH_PORT", 8090),
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        )
        cfg.data_dir.mkdir(parents=True, exist_ok=True)
        return cfg


def parse_ws_url(url: str, token: str) -> tuple[str, str, int, str, bool, dict[str, str]]:
    """Return (scheme, host, port, path, use_tls, headers) for the WS client."""
    from urllib.parse import urlparse

    parsed = urlparse(url)
    if parsed.scheme not in {"ws", "wss"}:
        raise ValueError("ONEBOT_WS_URL 必须是 ws:// 或 wss:// 地址")
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme == "wss" else 80)
    path = parsed.path or "/"
    if parsed.query:
        path += "?" + parsed.query
    headers: dict[str, str] = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return parsed.scheme, host, port, path, parsed.scheme == "wss", headers
