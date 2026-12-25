import unittest
from datetime import datetime, timezone

from hmp_bot.models import HaulMpProfile, ServerInfo
from hmp_bot.render import render_servers, render_text


class TextTests(unittest.TestCase):
    def test_all_fields(self):
        profile = HaulMpProfile(
            handle="kyyz",
            name="kyyz",
            player_no=1,
            register_time=datetime(2026, 9, 9, tzinfo=timezone.utc),
            group_name="项目管理",
            company_name="HaulMP",
            company_tag="HAUL",
            vtc_role="公司董事",
            km=44810,
            hours=58.6,
            last_online=datetime(2026, 12, 8, 15, 54, tzinfo=timezone.utc),
        )
        text = render_text(profile)
        for key in (
            "HaulMP 玩家查询",
            "🆔HMP ID：1",
            "😈玩家用户名：@kyyz",
            "🏁总里程",
            "✈️运输单数/驾驶时长",
            "🚫是否封禁",
        ):
            self.assertIn(key, text)
        for symbol in ("🆔", "🤓", "😈", "🗓", "⚔️", "🚛", "🏁", "🚫", "🟢", "🛜", "🚻", "📶", "✈️"):
            self.assertIn(symbol, text)
        self.assertNotIn("TMP", text)
        self.assertNotIn("支持者", text)
        self.assertNotIn("国家：", text)
        self.assertIn("🟢在线状态：游戏", text)
        self.assertNotIn("论坛在线", text)
        self.assertNotIn("论坛离线", text)
        self.assertEqual(text.count("🟢在线状态："), 1)
        self.assertIn("🛜当前所在服务器：未找到玩家服务器", text)
        self.assertIn("🚻当前位置：未找到玩家位置", text)
        self.assertIn("🏁今日里程：0 km", text)

    def test_location(self):
        profile = HaulMpProfile(
            handle="kyyz",
            name="kyyz",
            game_online=True,
            server_name="Traffic 1",
            location_country="Bulgaria",
            location_city="Sofia",
        )
        text = render_text(profile)
        self.assertIn("🟢在线状态：游戏在线", text)
        self.assertIn("🛜当前所在服务器：Traffic 1", text)
        self.assertIn("🚻当前位置：保加利亚-索非亚", text)
        france = HaulMpProfile(handle="x", game_online=True, location_country="France", location_city="Paris")
        self.assertIn("🚻当前位置：法国-巴黎", render_text(france))

    def test_banned(self):
        profile = HaulMpProfile(handle="bad", banned=True, ban_reason="§2.2 Collisions")
        text = render_text(profile)
        self.assertIn("🚫是否封禁：是", text)
        self.assertIn("🚫封禁原因", text)

    def test_servers_with_counts_and_offline_state(self):
        servers = [
            ServerInfo("europe1", "Europe 1", True, 1552),
            ServerInfo("traffic", "Traffic 1", True, 238),
            ServerInfo("events", "Events", False, 0),
        ]
        text = render_servers(servers, "Asia/Shanghai", datetime(2026, 12, 25, 15, 30, tzinfo=timezone.utc))
        self.assertIn("【HaulMP 服务器在线人数】", text)
        self.assertIn("🟢 Europe 1：1,552 人在线", text)
        self.assertIn("🟢 Traffic 1：238 人在线", text)
        self.assertIn("🔴 Events：服务器离线", text)
        self.assertIn("合计：1,790 人在线", text)
        self.assertIn("查询时间：2026-12-25 23:30", text)


if __name__ == "__main__":
    unittest.main()
