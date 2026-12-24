import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from hmp_bot.names import name_key
from hmp_bot.presence import GamePresence

TZ = timezone(timedelta(hours=8))
T0 = datetime(2026, 12, 24, 12, 0, tzinfo=TZ)


class NameKeyTests(unittest.TestCase):
    def test_tag_case_and_punctuation(self):
        self.assertEqual(name_key("[LVYE] Cheng Yu"), name_key("cheng-yu"))

    def test_accents(self):
        self.assertEqual(name_key("José Silva"), "josesilva")

    def test_empty_after_tag_strip(self):
        self.assertEqual(name_key("[TAG] !!!"), "")


class PresenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "game_presence.json"
        self.store = GamePresence(self.path, "Asia/Shanghai")

    def tearDown(self):
        self.temp.cleanup()

    def test_online_snapshot_is_found_by_profile_name_or_handle(self):
        self.assertEqual(self.store.record_online_names(["[LVYE] Cheng Yu", "Other"], at=T0), 2)
        self.assertEqual(self.store.last_online_for("chengyu520", "[LVYE] Cheng Yu"), T0)
        self.assertIsNone(self.store.last_online_for("never-seen"))

    def test_later_snapshot_moves_last_seen_forward(self):
        self.store.record_online_names(["Cheng Yu"], at=T0)
        later = T0 + timedelta(seconds=30)
        self.store.record_online_names(["Cheng Yu"], at=later)
        self.assertEqual(self.store.last_online_for("cheng yu"), later)

    def test_absence_keeps_last_confirmed_game_time(self):
        self.store.record_online_names(["Cheng Yu"], at=T0)
        self.store.record_online_names(["Someone Else"], at=T0 + timedelta(seconds=30))
        self.assertEqual(self.store.last_online_for("Cheng Yu"), T0)

    def test_mark_online_and_persist_across_restart(self):
        self.assertEqual(self.store.mark_online("kyyz", "@KYYZ", at=T0), T0)
        loaded = GamePresence(self.path, "Asia/Shanghai")
        self.assertEqual(loaded.last_online_for("kyyz"), T0)
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(raw["version"], 2)
        self.assertIn("kyyz", raw["last_seen"])

    def test_legacy_per_handle_file_is_ignored(self):
        legacy = {"kyyz": {"last_online": T0.isoformat(), "last_seen": T0.isoformat()}}
        self.path.write_text(json.dumps(legacy), encoding="utf-8")
        loaded = GamePresence(self.path, "Asia/Shanghai")
        self.assertIsNone(loaded.last_online_for("kyyz", "kyyz"))


if __name__ == "__main__":
    unittest.main()
