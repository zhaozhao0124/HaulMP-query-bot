import unittest

from hmp_bot.onebot.protocol import parse_event, parse_query, trigger_regex

WORDS = ["HMP查询", "HaulMP查询"]


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.pattern = trigger_regex(WORDS)

    def test_query_without_at(self):
        event = parse_event(
            {
                "post_type": "message",
                "message_type": "group",
                "self_id": 10001,
                "user_id": 20002,
                "group_id": 30003,
                "message_id": 40004,
                "message": [{"type": "text", "data": {"text": "HMP查询 kyyz"}}],
                "raw_message": "HMP查询 kyyz",
            }
        )
        self.assertIsNotNone(event)
        self.assertEqual(parse_query(event.text, self.pattern), "kyyz")

    def test_no_space(self):
        self.assertEqual(parse_query("HMP查询kyyz", self.pattern), "kyyz")

    def test_numeric_handle(self):
        self.assertEqual(parse_query("HMP查询 3485224306", self.pattern), "3485224306")

    def test_display_name_with_spaces(self):
        self.assertEqual(parse_query("HMP查询 玩家 名称", self.pattern), "玩家 名称")
        self.assertEqual(parse_query("HMP查询 P.D.G ROYAL TRANSIT", self.pattern), "P.D.G ROYAL TRANSIT")

    def test_leading_at_is_ignored(self):
        event = parse_event(
            {
                "post_type": "message",
                "message_type": "group",
                "self_id": 10001,
                "user_id": 20002,
                "group_id": 30003,
                "message": [
                    {"type": "at", "data": {"qq": "10001"}},
                    {"type": "text", "data": {"text": " HMP查询 kyyz"}},
                ],
                "raw_message": "[CQ:at,qq=10001] HMP查询 kyyz",
            }
        )
        self.assertEqual(parse_query(event.text, self.pattern), "kyyz")

    def test_normal_chat_not_matched(self):
        self.assertIsNone(parse_query("今天 HMP查询 了吗", self.pattern))
        self.assertIsNone(parse_query("查询 kyyz", self.pattern))

    def test_usage_without_key_not_matched(self):
        self.assertIsNone(parse_query("HMP查询", self.pattern))


if __name__ == "__main__":
    unittest.main()
