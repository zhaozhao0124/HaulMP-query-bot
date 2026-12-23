import tempfile
import unittest
from datetime import date
from pathlib import Path

from hmp_bot.daily import DailyMileage


class DailyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "daily_km.json"
        self.store = DailyMileage(self.path, "UTC")

    def tearDown(self):
        self.temp.cleanup()

    def test_first_query_is_zero(self):
        self.assertEqual(self.store.update("kyyz", 100, today=date(2026, 12, 9)), 0)

    def test_same_day_delta(self):
        self.store.update("kyyz", 100, today=date(2026, 12, 9))
        self.assertEqual(self.store.update("kyyz", 150, today=date(2026, 12, 9)), 50)
        self.assertEqual(self.store.update("kyyz", 220, today=date(2026, 12, 9)), 120)

    def test_yesterday_baseline(self):
        self.store.update("kyyz", 100, today=date(2026, 12, 8))
        self.assertEqual(self.store.update("kyyz", 180, today=date(2026, 12, 9)), 80)

    def test_reset_is_zero(self):
        self.store.update("kyyz", 1000, today=date(2026, 12, 9))
        self.assertEqual(self.store.update("kyyz", 50, today=date(2026, 12, 9)), 0)


if __name__ == "__main__":
    unittest.main()
