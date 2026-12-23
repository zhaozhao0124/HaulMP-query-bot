import asyncio
import base64
import hashlib
import json
import struct
import unittest

from hmp_bot.config import Config
from hmp_bot.onebot.client import OneBotClient

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


async def read_frame(reader: asyncio.StreamReader):
    first, second = await reader.readexactly(2)
    opcode = first & 0x0F
    masked = bool(second & 0x80)
    length = second & 0x7F
    if length == 126:
        (length,) = struct.unpack("!H", await reader.readexactly(2))
    elif length == 127:
        (length,) = struct.unpack("!Q", await reader.readexactly(8))
    mask = await reader.readexactly(4) if masked else b""
    payload = await reader.readexactly(length) if length else b""
    if masked:
        payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    return opcode, payload


async def send_frame(writer: asyncio.StreamWriter, payload: dict | bytes):
    if isinstance(payload, dict):
        data = json.dumps(payload, ensure_ascii=False).encode()
    else:
        data = payload
    header = bytearray([0x81])
    if len(data) < 126:
        header.append(len(data))
    elif len(data) < 65536:
        header.append(126)
        header.extend(struct.pack("!H", len(data)))
    else:
        header.append(127)
        header.extend(struct.pack("!Q", len(data)))
    writer.write(bytes(header) + data)
    await writer.drain()


class WsClientTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.sent = []
        self.event_sent = asyncio.Event()
        self.server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]

    async def asyncTearDown(self):
        self.server.close()
        await self.server.wait_closed()

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        try:
            request = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1")
            key = ""
            for line in request.split("\r\n"):
                if line.lower().startswith("sec-websocket-key:"):
                    key = line.split(":", 1)[1].strip()
            accept = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()
            writer.write(
                (
                    "HTTP/1.1 101 Switching Protocols\r\n"
                    "Upgrade: websocket\r\n"
                    "Connection: Upgrade\r\n"
                    f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
                ).encode()
            )
            await writer.drain()

            opcode, payload = await read_frame(reader)  # get_login_info
            action = json.loads(payload)
            await send_frame(
                writer,
                {
                    "status": "ok",
                    "retcode": 0,
                    "data": {"user_id": 10001, "nickname": "HMP Bot"},
                    "echo": action.get("echo"),
                },
            )

            await send_frame(
                writer,
                {
                    "post_type": "message",
                    "message_type": "group",
                    "self_id": 10001,
                    "user_id": 20002,
                    "group_id": 30003,
                    "message_id": 40004,
                    "message": [
                        {"type": "at", "data": {"qq": "10001"}},
                        {"type": "text", "data": {"text": " 查询 5350273"}},
                    ],
                    "raw_message": " 查询 5350273",
                },
            )
            opcode, payload = await read_frame(reader)  # send_group_msg
            self.sent.append(json.loads(payload))
            self.event_sent.set()
            action = self.sent[-1]
            await send_frame(
                writer,
                {"status": "ok", "retcode": 0, "data": {"message_id": 1}, "echo": action.get("echo")},
            )
            await asyncio.sleep(0.2)
        except Exception as exc:
            import traceback

            traceback.print_exc()
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass

    async def test_connect_event_and_send(self):
        cfg = Config(ws_url=f"ws://127.0.0.1:{self.port}", access_token="test-token")

        async def on_event(event):
            if event.get("post_type") == "message":
                await client.send_group_msg(
                    event["group_id"],
                    [{"type": "text", "data": {"text": "ok"}}],
                )

        client = OneBotClient(cfg, on_event)
        task = asyncio.create_task(client.run())
        try:
            self.assertTrue(await client.wait_connected(5.0))
            await asyncio.wait_for(self.event_sent.wait(), timeout=5.0)
            await asyncio.sleep(0.1)
            self.assertEqual(client.login.get("user_id"), 10001)
            self.assertTrue(self.sent)
            self.assertEqual(self.sent[0]["action"], "send_group_msg")
            self.assertEqual(self.sent[0]["params"]["group_id"], 30003)
        finally:
            client.stop()
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass


if __name__ == "__main__":
    unittest.main()
