import base64
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hmp_bot.bot import HmpBot
from hmp_bot.config import Config
from hmp_bot.models import HaulMpProfile, ServerInfo


class BotTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.cfg = Config(
            data_dir=Path(self.temp.name),
            bot_qq="10001",
            quote_reply=False,
        )
        self.bot = HmpBot(self.cfg)
        self.sent = []

        async def fake_query(key, **kwargs):
            return HaulMpProfile(handle=key, name="kyyz", player_no=1, km=44810, hours=58.6)

        async def fake_send(group_id, message):
            self.sent.append((group_id, message))

        self.bot.service.query = fake_query
        async def fake_server_players(server_name):
            return []
        self.bot.service.live_players_on_server = fake_server_players
        self.bot.client.send_group_msg = fake_send

    async def asyncTearDown(self):
        self.temp.cleanup()

    def _event(self, text):
        return {
            "post_type": "message",
            "message_type": "group",
            "self_id": 10001,
            "user_id": 20002,
            "group_id": 30003,
            "message_id": 40004,
            "message": [{"type": "text", "data": {"text": text}}],
            "raw_message": text,
        }

    async def test_group_no_at(self):
        event = {
            "post_type": "message",
            "message_type": "group",
            "self_id": 10001,
            "user_id": 20002,
            "group_id": 30003,
            "message_id": 40004,
            "message": [{"type": "text", "data": {"text": "HMP查询 kyyz"}}],
            "raw_message": "HMP查询 kyyz",
        }
        await self.bot.on_event(event)
        self.assertEqual(len(self.sent), 1)
        _, message = self.sent[0]
        text = "\n".join(seg["data"]["text"] for seg in message if seg["type"] == "text")
        self.assertIn("HaulMP 玩家查询", text)
        self.assertIn("HMP ID：1", text)
        self.assertFalse(any(seg["type"] == "image" for seg in message))
        self.assertFalse(any(seg["type"] == "at" for seg in message))

    async def test_normal_chat_ignored(self):
        event = {
            "post_type": "message",
            "message_type": "group",
            "self_id": 10001,
            "user_id": 20002,
            "group_id": 30003,
            "message": [{"type": "text", "data": {"text": "今天 HMP查询 了吗"}}],
            "raw_message": "今天 HMP查询 了吗",
        }
        await self.bot.on_event(event)
        self.assertEqual(self.sent, [])

    async def test_servers_command_reports_counts_and_total(self):
        async def fake_servers():
            return [
                ServerInfo("europe1", "Europe 1", True, 1552),
                ServerInfo("traffic", "Traffic 1", True, 238),
                ServerInfo("events", "Events", False, 0),
            ]

        self.bot.service.list_servers = fake_servers
        await self.bot.on_event(self._event("HMP服务器"))
        self.assertEqual(len(self.sent), 1)
        _, message = self.sent[0]
        text = "\n".join(seg["data"]["text"] for seg in message if seg["type"] == "text")
        self.assertIn("HaulMP 服务器在线人数", text)
        self.assertIn("Europe 1：1,552 人在线", text)
        self.assertIn("合计：1,790 人在线", text)
        self.assertFalse(any(seg["type"] == "image" for seg in message))

    async def test_menu_command_returns_all_commands(self):
        await self.bot.on_event(self._event("HMP菜单"))
        self.assertEqual(len(self.sent), 1)
        _, message = self.sent[0]
        text = "\n".join(seg["data"]["text"] for seg in message if seg["type"] == "text")
        for name in ("HMP查询", "HaulMP查询", "HMP服务器", "HMP定位", "HMP菜单"):
            self.assertIn(name, text)
        self.assertNotIn("用法", text)
        self.assertNotIn("说明", text)
        self.assertNotIn("无需 @ 机器人", text)
        self.assertFalse(any(seg["type"] == "image" for seg in message))
        await self.bot.on_event(self._event("菜单"))
        self.assertEqual(len(self.sent), 1)
        await self.bot.on_event(self._event("HMP 菜单"))
        self.assertEqual(len(self.sent), 2)
        _, message = self.sent[1]
        text = "\n".join(seg["data"]["text"] for seg in message if seg["type"] == "text")
        self.assertIn("HaulMP 查询机器人 · 指令菜单", text)

    async def test_locate_command_sends_text_and_map_image(self):
        async def fake_profile(key, **kwargs):
            return HaulMpProfile(
                handle=key,
                name="kyyz",
                player_no=1,
                game_online=True,
                server_name="Traffic 1",
                game_x=15000.0,
                game_z=15000.0,
                location_country="Germany",
                location_city="Berlin",
            )

        self.bot.service.query = fake_profile
        with patch("hmp_bot.bot.render_player_map", return_value=b"\xff\xd8" + b"x" * 12000):
            await self.bot.on_event(self._event("HMP定位+kyyz"))
        self.assertEqual(len(self.sent), 1)
        _, message = self.sent[0]
        self.assertEqual([seg["type"] for seg in message], ["text", "image"])
        text = message[0]["data"]["text"]
        self.assertIn("HaulMP 玩家定位", text)
        self.assertIn("Traffic 1", text)
        self.assertIn("位置：德国-柏林", text)
        self.assertNotIn("坐标", text)
        self.assertNotIn("官方地图", text)
        self.assertNotIn("map.haulmp.com", text)
        image_data = message[1]["data"]["file"]
        self.assertTrue(image_data.startswith("base64://"))
        raw = base64.b64decode(image_data[len("base64://"):])
        self.assertTrue(raw.startswith(b"\xff\xd8"))
        self.assertGreater(len(raw), 10_000)

    async def test_locate_command_for_offline_player_has_no_image(self):
        async def fake_profile(key, **kwargs):
            return HaulMpProfile(handle=key, name="kyyz", player_no=1, game_online=False)

        self.bot.service.query = fake_profile
        await self.bot.on_event(self._event("HMP定位 kyyz"))
        self.assertEqual(len(self.sent), 1)
        _, message = self.sent[0]
        text = "\n".join(seg["data"]["text"] for seg in message if seg["type"] == "text")
        self.assertIn("不在游戏中在线", text)
        self.assertFalse(any(seg["type"] == "image" for seg in message))

    async def test_locate_without_player_shows_usage(self):
        await self.bot.on_event(self._event("HMP定位"))
        self.assertEqual(len(self.sent), 1)
        _, message = self.sent[0]
        text = "\n".join(seg["data"]["text"] for seg in message if seg["type"] == "text")
        self.assertIn("HMP服务器", text)
        self.assertIn("HMP定位 kyyz", text)


if __name__ == "__main__":
    unittest.main()
