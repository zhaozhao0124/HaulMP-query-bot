import tempfile
import unittest
from pathlib import Path

from hmp_bot.presence import GamePresence


class PresenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = GamePresence(Path(self.temp.name) / "game_presence.json", "UTC")

    def tearDown(self):
        self.temp.cleanup()

    def test_online_then_offline_keeps_game_time(self):
        seen = self.store.update("kyyz", True)
        self.assertIsNotNone(seen)
        self.assertEqual(self.store.update("kyyz", False), seen)
        self.assertEqual(self.store.update("kyyz", None), seen)

    def test_never_seen(self):
        self.assertIsNone(self.store.update("new", False))


if __name__ == "__main__":
    unittest.main()
