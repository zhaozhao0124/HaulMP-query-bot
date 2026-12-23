import tempfile
import threading
import unittest
import urllib.request
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path

from hmp_bot.config import Config
from hmp_bot.models import HaulMpProfile
from hmp_bot.server import QueryApp, _make_handler


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        cfg = Config(data_dir=Path(self.temp.name), timezone="Asia/Shanghai")
        self.app = QueryApp(cfg)
        self.profile = HaulMpProfile(
            handle="kyyz",
            name="kyyz",
            player_no=1,
            register_time=datetime(2026, 9, 9, tzinfo=timezone.utc),
            group_name="项目管理",
            company_name="HaulMP",
        )
        self.app.profile = lambda key, refresh=False: self.profile
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(self.app))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.temp.cleanup()

    def test_text_endpoint(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/text/kyyz", timeout=5) as resp:
            text = resp.read().decode("utf-8")
        self.assertEqual(resp.status, 200)
        self.assertIn("HaulMP 玩家查询", text)
        self.assertIn("HMP ID：1", text)

    def test_health(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health", timeout=5) as resp:
            self.assertEqual(resp.status, 200)


if __name__ == "__main__":
    unittest.main()
