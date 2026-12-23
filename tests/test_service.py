import tempfile
import unittest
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


if __name__ == "__main__":
    unittest.main()
