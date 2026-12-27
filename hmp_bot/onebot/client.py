"""Minimal OneBot v11 WebSocket client (RFC 6455) for SnowLuma.

SnowLuma exposes a onebot v11 WebSocket server (default ``ws://host:3001``).
Only a small part of the protocol is needed: receive message events and call
``send_group_msg`` / ``send_private_msg`` / ``get_login_info``.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import ssl
import struct
import uuid
from typing import Any, Awaitable, Callable

from ..config import Config, parse_ws_url

log = logging.getLogger(__name__)

OP_CONT = 0x0
OP_TEXT = 0x1
OP_BINARY = 0x2
OP_CLOSE = 0x8
OP_PING = 0x9
OP_PONG = 0xA


class OneBotError(Exception):
    pass


class OneBotClient:
    def __init__(
        self,
        cfg: Config,
        on_event: Callable[[dict], Awaitable[None]],
    ):
        self.cfg = cfg
        self.on_event = on_event
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._pending: dict[str, asyncio.Future] = {}
        self._stop = asyncio.Event()
        self._tasks: set[asyncio.Task] = set()
        self._login: dict = {}
        self._connected = asyncio.Event()

    @property
    def login(self) -> dict:
        return self._login

    @property
    def connected(self) -> bool:
        return self._connected.is_set()

    def stop(self) -> None:
        self._stop.set()

    async def run(self) -> None:
        backoff = 3.0
        while not self._stop.is_set():
            try:
                await self._connect()
                backoff = 3.0
                receive = asyncio.create_task(self._receive_loop())
                try:
                    await self._fetch_login()
                    await receive
                finally:
                    receive.cancel()
                    try:
                        await receive
                    except (asyncio.CancelledError, Exception):
                        pass
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("OneBot 连接断开: %s", exc)
            finally:
                self._connected.clear()
                await self._close_transport()
                self._fail_pending(OneBotError("连接已断开"))
            if self._stop.is_set():
                break
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=backoff)
                break
            except asyncio.TimeoutError:
                backoff = min(backoff * 1.6, 30.0)

    async def wait_connected(self, timeout: float = 15.0) -> bool:
        try:
            await asyncio.wait_for(self._connected.wait(), timeout=timeout)
            return True
        except asyncio.TimeoutError:
            return False

    async def _connect(self) -> None:
        scheme, host, port, path, use_tls, headers = parse_ws_url(self.cfg.ws_url, self.cfg.access_token)
        if self.cfg.access_token and "access_token=" not in path:
            # OneBot implementations disagree on header vs. query token; send
            # both so SnowLuma and NapCat-style servers work unchanged.
            from urllib.parse import quote

            separator = "&" if "?" in path else "?"
            path = f"{path}{separator}access_token={quote(self.cfg.access_token, safe='')}"
        log.info("正在连接 SnowLuma OneBot: %s://%s:%s%s", scheme, host, port, path.split("?", 1)[0])
        ssl_context = ssl.create_default_context() if use_tls else None
        self._reader, self._writer = await asyncio.wait_for(
            asyncio.open_connection(
                host,
                port,
                ssl=ssl_context,
                server_hostname=host if use_tls else None,
            ),
            timeout=12.0,
        )

        key = base64.b64encode(os.urandom(16)).decode()
        host_header = host if port in (80, 443) else f"{host}:{port}"
        lines = [
            f"GET {path or '/'} HTTP/1.1",
            f"Host: {host_header}",
            "Upgrade: websocket",
            "Connection: Upgrade",
            f"Sec-WebSocket-Key: {key}",
            "Sec-WebSocket-Version: 13",
            "User-Agent: hmp-query/1.0",
        ]
        for name, value in headers.items():
            lines.append(f"{name}: {value}")
        request = "\r\n".join(lines) + "\r\n\r\n"
        self._writer.write(request.encode("utf-8"))
        await self._writer.drain()

        raw = await asyncio.wait_for(self._reader.readuntil(b"\r\n\r\n"), timeout=12.0)
        head = raw.decode("latin-1", "replace").split("\r\n")
        status_line = head[0] if head else ""
        if " 101 " not in status_line:
            detail = status_line
            for line in head[1:]:
                if line.lower().startswith("sec-websocket-accept"):
                    continue
            raise OneBotError(f"WebSocket 握手失败: {detail}")
        self._connected.set()
        log.info("OneBot 已连接")

    async def _fetch_login(self) -> None:
        try:
            info = await self.call("get_login_info", {}, timeout=8.0)
            if isinstance(info, dict):
                self._login = info
                log.info(
                    "机器人账号: %s (%s)",
                    info.get("nickname") or "?",
                    info.get("user_id") or "?",
                )
        except Exception as exc:
            log.debug("get_login_info 失败: %s", exc)

    async def _receive_loop(self) -> None:
        assert self._reader is not None
        buffer = bytearray()
        fragments: list[bytes] = []
        fragment_opcode = OP_TEXT
        while not self._stop.is_set():
            fin, opcode, payload = await self._read_frame()
            if opcode == OP_PING:
                await self._send_frame(OP_PONG, payload)
                continue
            if opcode == OP_PONG:
                continue
            if opcode == OP_CLOSE:
                raise OneBotError("服务器关闭了连接")
            if opcode in (OP_TEXT, OP_BINARY):
                fragments = [payload]
                fragment_opcode = opcode
                if not fin:
                    continue
                data = payload
            elif opcode == OP_CONT:
                fragments.append(payload)
                if not fin:
                    continue
                data = b"".join(fragments)
                fragments = []
            else:
                continue

            if fragment_opcode == OP_BINARY:
                continue
            try:
                event = json.loads(data.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if not isinstance(event, dict):
                continue
            echo = event.get("echo")
            if echo is not None and str(echo) in self._pending:
                future = self._pending.pop(str(echo))
                if not future.done():
                    future.set_result(event)
                continue
            task = asyncio.create_task(self._dispatch(event))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    async def _dispatch(self, event: dict) -> None:
        try:
            await self.on_event(event)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("处理 OneBot 事件失败")

    async def _read_frame(self) -> tuple[bool, int, bytes]:
        assert self._reader is not None
        first, second = await self._reader.readexactly(2)
        fin = bool(first & 0x80)
        opcode = first & 0x0F
        masked = bool(second & 0x80)
        length = second & 0x7F
        if length == 126:
            (length,) = struct.unpack("!H", await self._reader.readexactly(2))
        elif length == 127:
            (length,) = struct.unpack("!Q", await self._reader.readexactly(8))
        if length > 32 * 1024 * 1024:
            raise OneBotError("WebSocket 帧过大")
        mask = await self._reader.readexactly(4) if masked else b""
        payload = await self._reader.readexactly(length) if length else b""
        if masked and mask:
            payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        return fin, opcode, payload

    async def _send_frame(self, opcode: int, payload: bytes) -> None:
        if not self._writer or self._writer.is_closing():
            raise OneBotError("尚未连接")
        length = len(payload)
        header = bytearray([0x80 | opcode])
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", length))
        mask = os.urandom(4)
        header.extend(mask)
        masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        self._writer.write(bytes(header) + masked)
        await self._writer.drain()

    async def call(self, action: str, params: dict | None = None, timeout: float = 15.0) -> Any:
        if not self._writer or self._writer.is_closing():
            raise OneBotError("尚未连接")
        echo = uuid.uuid4().hex
        future = asyncio.get_running_loop().create_future()
        self._pending[echo] = future
        payload = {"action": action, "params": params or {}, "echo": echo}
        try:
            await self._send_frame(OP_TEXT, json.dumps(payload, ensure_ascii=False).encode("utf-8"))
            response = await asyncio.wait_for(future, timeout=timeout)
        finally:
            self._pending.pop(echo, None)
        if not isinstance(response, dict):
            return None
        if response.get("status") == "failed" or response.get("retcode") not in (0, None, "0"):
            raise OneBotError(
                f"{action} 失败: {response.get('retcode')} {response.get('message') or response.get('wording') or ''}"
            )
        return response.get("data")

    async def send_group_msg(self, group_id: str | int, message: list[dict]) -> Any:
        return await self.call("send_group_msg", {"group_id": int(group_id), "message": message})

    async def send_private_msg(self, user_id: str | int, message: list[dict]) -> Any:
        return await self.call("send_private_msg", {"user_id": int(user_id), "message": message})

    async def _close_transport(self) -> None:
        writer = self._writer
        self._writer = None
        self._reader = None
        if writer:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass

    def _fail_pending(self, exc: Exception) -> None:
        for future in list(self._pending.values()):
            if not future.done():
                future.set_exception(exc)
        self._pending.clear()
