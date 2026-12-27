"""Small local health endpoint for the HaulMP bot.

Only binds to localhost by default; meant for Uptime Kuma, the Greenleaf
monitor, or another local process on the same server.
"""

from __future__ import annotations

import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable

log = logging.getLogger(__name__)


class HealthServer:
    def __init__(
        self,
        host: str,
        port: int,
        provider: Callable[[], dict[str, Any]],
    ) -> None:
        self._provider = provider
        self._httpd = ThreadingHTTPServer((host, port), self._handler())
        self._httpd.daemon_threads = True
        self.host = host
        self.port = int(self._httpd.server_address[1])
        self._thread = threading.Thread(target=self._httpd.serve_forever, name="hmp-health", daemon=True)

    def _handler(self):
        server = self

        class Handler(BaseHTTPRequestHandler):
            def _send_json(self, status: int, data: dict[str, Any]) -> None:
                body = json.dumps(data, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:  # noqa: N802 - stdlib handler API
                path = self.path.split("?", 1)[0]
                if path not in {"/", "/health"}:
                    self._send_json(404, {"ok": False, "error": "not found"})
                    return
                try:
                    data = server._provider()
                except Exception as exc:  # health must never crash the bot
                    log.warning("健康检查状态读取失败: %s", exc)
                    self._send_json(503, {"ok": False, "status": "error", "service": "haulmp-query"})
                    return
                self._send_json(200 if data.get("ok") else 503, data)

            def log_message(self, fmt: str, *args: Any) -> None:
                return

        return Handler

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        try:
            self._httpd.shutdown()
        finally:
            self._httpd.server_close()
            self._thread.join(timeout=3)
