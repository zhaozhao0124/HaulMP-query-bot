import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from hmp_bot.config import Config
from hmp_bot.models import HaulMpProfile, PlayerNotFound
from hmp_bot.service import ProfileService


class ServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.cfg = Config(data_dir=Path(self.temp.name), cache_ttl=300)
        self.service = ProfileService(self.cfg)
        self.calls = 0

    def tearDown(self):
        self.temp.cleanup()

    async def test_cache(self):
        async def fake(key):
            self.calls += 1
            return HaulMpProfile(handle=key, name=key, km=1)

        self.service.provider.fetch = fake
        first = await self.service.query("kyyz")
        second = await self.service.query("KYYZ")
        self.assertEqual(first.handle, "kyyz")
        self.assertEqual(second.handle, "kyyz")
        self.assertEqual(self.calls, 1)

    async def test_empty_key(self):
        with self.assertRaises(PlayerNotFound):
            await self.service.query("  ")

    async def test_hmp_id_map(self):
        (Path(self.temp.name) / "hmp_ids.json").write_text(
            '{"66507": "chengyu520"}', encoding="utf-8"
        )
        service = ProfileService(self.cfg)
        seen = []

        async def fake(key):
            seen.append(key)
            return HaulMpProfile(handle=key, player_no=66507)

        service.provider.fetch = fake
        profile = await service.query("66507")
        self.assertEqual(seen, ["chengyu520"])
        self.assertEqual(profile.player_no, 66507)


class BackgroundFeatureTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.cfg = Config(data_dir=Path(self.temp.name), timezone="Asia/Shanghai")
        self.service = ProfileService(self.cfg)

    async def asyncTearDown(self):
        self.temp.cleanup()

    async def test_query_marks_game_online_when_live_map_found_player(self):
        async def fake(key):
            return HaulMpProfile(handle="kyyz", name="kyyz", player_no=1, km=100, game_online=True)

        self.service.provider.fetch = fake
        profile = await self.service.query("kyyz")
        self.assertIsNotNone(profile.last_online)
        self.assertEqual(profile.last_online, self.service.presence.last_online_for("kyyz"))

    async def test_query_offline_uses_last_live_map_observation(self):
        seen = datetime(2026, 12, 24, 12, 0, tzinfo=timezone(timedelta(hours=8)))
        self.service.presence.record_online_names(["[TAG] KYYZ"], at=seen)

        async def fake(key):
            return HaulMpProfile(handle="kyyz", name="KYYZ", player_no=1, km=100, game_online=False)

        self.service.provider.fetch = fake
        profile = await self.service.query("kyyz")
        self.assertEqual(profile.last_online, seen)

    async def test_query_without_presence_does_not_use_forum_or_vtc_time(self):
        async def fake(key):
            return HaulMpProfile(handle="newplayer", name="New Player", player_no=2, km=100, game_online=None)

        self.service.provider.fetch = fake
        profile = await self.service.query("newplayer")
        self.assertIsNone(profile.last_online)

    async def test_refresh_daily_baselines_uses_fresh_total_km(self):
        now = datetime.now(timezone(timedelta(hours=8)))
        self.service.daily.update("alice", 100, at=now)
        seen = []

        async def fake_total(handle):
            seen.append(handle)
            return "alice", 150

        self.service.provider.fetch_total_km = fake_total
        updated = await self.service.refresh_daily_baselines()
        self.assertEqual(updated, 1)
        self.assertEqual(seen, ["alice"])
        self.assertEqual(self.service.daily.data["alice"]["last_total"], 150)
        self.assertEqual(self.service.daily.update("alice", 150, at=now), 50)

    async def test_refresh_uses_batch_timestamp_for_pre_midnight_snapshot(self):
        tz = timezone(timedelta(hours=8))
        pre = datetime(2026, 12, 23, 23, 59, 25, tzinfo=tz)
        self.service.daily.update("alice", 100, at=pre)

        async def fake_total(handle):
            return "alice", 150

        self.service.provider.fetch_total_km = fake_total
        await self.service.refresh_daily_baselines(at=pre)
        self.assertEqual(self.service.daily.data["alice"]["date"], "2026-12-23")
        self.assertEqual(self.service.daily.data["alice"]["last_total"], 150)
        after = pre + timedelta(minutes=2)
        self.assertEqual(self.service.daily.update("alice", 200, at=after), 50)
        self.assertEqual(self.service.daily.data["alice"]["date"], "2026-12-24")

    async def test_poll_game_presence_records_all_live_names(self):
        async def fake_snapshot(*, force=False):
            return [("Europe 1", {"name": "[LVYE] Cheng Yu"})], True

        self.service.provider.live_snapshot = fake_snapshot
        self.assertTrue(await self.service.poll_game_presence())
        self.assertIsNotNone(self.service.presence.last_online_for("chengyu"))

    async def test_live_players_on_server_filters_other_servers(self):
        async def fake_snapshot(*, force=False):
            return [
                ("Europe 1", {"name": "Player A", "x": 1, "z": 2}),
                ("Traffic 1", {"name": "Player B", "x": 3, "z": 4}),
            ], True

        self.service.provider.live_snapshot = fake_snapshot
        rows = await self.service.live_players_on_server("Europe 1")
        self.assertEqual(rows, [{"name": "Player A", "x": 1, "z": 2}])


if __name__ == "__main__":
    unittest.main()
