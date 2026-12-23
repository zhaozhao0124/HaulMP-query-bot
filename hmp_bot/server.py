"""Tiny HTTP API for HaulMP-only text queries."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import re
import threading
import time
from dataclasses import asdict
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .config import Config
from .models import HaulMpProfile, PlayerNotFound
from .render import render_text
from .service import ProfileService

log = logging.getLogger("haulmp-api")

TEXT_RE = re.compile(r"^/api/text/([A-Za-z0-9_.\-]{1,64})/?$")
PLAYER_RE = re.compile(r"^/api/player/([A-Za-z0-9_.\-]{1,64})/?$")


def _jsonable(value):
    if isinstance(value, datetime):
        return value.isoformat()
    return value


class QueryApp:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.cache: dict[str, tuple[float, HaulMpProfile]] = {}
        self.lock = threading.Lock()

    def profile(self, key: str, refresh: bool = False) -> HaulMpProfile:
        cache_key = key.lower()
        now = time.monotonic()
        if not refresh:
            with self.lock:
                hit = self.cache.get(cache_key)
            if hit and hit[0] > now:
                return hit[1]
        service = ProfileService(self.cfg)
        profile = asyncio.run(service.query(key, use_cache=not refresh))
        with self.lock:
            self.cache[cache_key] = (time.monotonic() + self.cfg.cache_ttl, profile)
        return profile


def _make_handler(app: QueryApp):
    class Handler(BaseHTTPRequestHandler):
        server_version = "HaulMPQuery/1.0"

        def log_message(self, fmt, *args):
            log.info("%s - %s", self.address_string(), fmt % args)

        def _authorized(self) -> bool:
            if not app.cfg.server_api_key:
                return True
            supplied = self.headers.get("X-API-Key", "")
            if not supplied:
                auth = self.headers.get("Authorization", "")
                if auth.lower().startswith("bearer "):
                    supplied = auth[7:].strip()
            return supplied == app.cfg.server_api_key

        def _send(self, status: int, body: bytes, content_type: str):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _text(self, status: int, text: str):
            self._send(status, text.encode("utf-8"), "text/plain; charset=utf-8")

        def _json(self, status: int, data):
            body = json.dumps(data, ensure_ascii=False, indent=2, default=_jsonable).encode("utf-8")
            self._send(status, body, "application/json; charset=utf-8")

        def do_GET(self):
            parsed = urlparse(self.path)
            path = parsed.path
            if path in {"/", "/health"}:
                self._json(200, {"status": "ok", "service": "haulmp-query"})
                return
            if not self._authorized():
                self._json(401, {"error": "unauthorized"})
                return

            match = TEXT_RE.match(path)
            if match:
                key = match.group(1)
                refresh = parse_qs(parsed.query).get("refresh", ["0"])[0] in {"1", "true", "yes"}
                try:
                    profile = app.profile(key, refresh=refresh)
                except PlayerNotFound:
                    self._text(404, f"未找到 HaulMP 玩家：{key}")
                    return
                except Exception as exc:
                    log.warning("query %s failed: %s", key, exc)
                    self._text(502, "查询失败，请稍后再试")
                    return
                self._text(200, render_text(profile, app.cfg.timezone))
                return

            match = PLAYER_RE.match(path)
            if match:
                key = match.group(1)
                refresh = parse_qs(parsed.query).get("refresh", ["0"])[0] in {"1", "true", "yes"}
                try:
                    profile = app.profile(key, refresh=refresh)
                except PlayerNotFound:
                    self._json(404, {"error": f"HaulMP player {key} not found"})
                    return
                except Exception as exc:
                    log.warning("query %s failed: %s", key, exc)
                    self._json(502, {"error": "upstream unavailable"})
                    return
                self._json(200, asdict(profile))
                return

            self._json(404, {"error": "not found", "routes": ["/api/text/{handle}", "/api/player/{handle}"]})

    return Handler


def main() -> int:
    parser = argparse.ArgumentParser(description="HaulMP query text API")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--env", default=".env")
    args = parser.parse_args()

    cfg = Config.load(args.env)
    logging.basicConfig(
        level=getattr(logging, cfg.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    app = QueryApp(cfg)
    server = ThreadingHTTPServer((args.host, args.port), _make_handler(app))
    server.daemon_threads = True
    log.info("HaulMP 查询文字 API: http://%s:%s/api/text/{HMP用户名}", args.host, args.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
