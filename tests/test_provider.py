import time
import unittest
from unittest.mock import AsyncMock, patch

from hmp_bot.models import HaulMpProfile, ProviderError
from hmp_bot.providers.haulmp import HaulMpProvider


class ProviderHelperTests(unittest.IsolatedAsyncioTestCase):
    async def test_fill_game_stores_server_and_coordinates(self):
        provider = HaulMpProvider()
        provider._live_rows = [("Europe 1", {"name": "[LVYE] Kyyz", "x": "1234.5", "z": -200.5})]
        provider._live_at = time.monotonic()
        provider._live_complete = True

        async def fake_resolve(x, z):
            return "Berlin", "Germany"

        provider._resolve_city = fake_resolve
        profile = HaulMpProfile(handle="kyyz", name="kyyz")
        await provider._fill_game(profile)
        self.assertTrue(profile.game_online)
        self.assertEqual(profile.server_name, "Europe 1")
        self.assertAlmostEqual(profile.game_x, 1234.5)
        self.assertAlmostEqual(profile.game_z, -200.5)
        self.assertEqual(profile.location_city, "Berlin")

    async def test_partial_live_snapshot_does_not_mark_missing_as_offline(self):
        provider = HaulMpProvider()
        provider._live_rows = []
        provider._live_at = time.monotonic()
        provider._live_complete = False
        profile = HaulMpProfile(handle="kyyz", name="kyyz")
        await provider._fill_game(profile)
        self.assertIsNone(profile.game_online)

    async def test_fetch_servers_parses_counts(self):
        payload = [
            {"id": "europe1", "name": "Europe 1", "online": True, "players": 1552},
            {"id": "events", "name": "Events", "online": False, "players": 0},
        ]
        with patch("hmp_bot.providers.haulmp.aget_json", new=AsyncMock(return_value=payload)):
            servers = await HaulMpProvider().fetch_servers()
        self.assertEqual([s.name for s in servers], ["Europe 1", "Events"])
        self.assertEqual(servers[0].players, 1552)
        self.assertTrue(servers[0].online)
        self.assertFalse(servers[1].online)

    async def test_fetch_servers_rejects_invalid_payload(self):
        with patch("hmp_bot.providers.haulmp.aget_json", new=AsyncMock(return_value={"error": "x"})):
            with self.assertRaises(ProviderError):
                await HaulMpProvider().fetch_servers()


if __name__ == "__main__":
    unittest.main()
