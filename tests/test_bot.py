import tempfile
import unittest
from pathlib import Path

from hmp_bot.bot import HmpBot
from hmp_bot.config import Config
from hmp_bot.models import HaulMpProfile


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
        self.bot.client.send_group_msg = fake_send

    async def asyncTearDown(self):
        self.temp.cleanup()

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


if __name__ == "__main__":
    unittest.main()
