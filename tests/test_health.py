import json
import unittest
import urllib.error
import urllib.request

from hmp_bot.health import HealthServer


class HealthTests(unittest.TestCase):
    def test_health_endpoint_ok_degraded_and_404(self):
        state = {"ok": True, "status": "ok", "service": "haulmp-query"}
        server = HealthServer("127.0.0.1", 0, lambda: state)
        server.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{server.port}/health", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(json.loads(resp.read())["status"], "ok")

            state = {"ok": False, "status": "degraded", "service": "haulmp-query"}
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"http://127.0.0.1:{server.port}/health", timeout=5)
            self.assertEqual(ctx.exception.code, 503)
            self.assertEqual(json.loads(ctx.exception.read())["status"], "degraded")

            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"http://127.0.0.1:{server.port}/other", timeout=5)
            self.assertEqual(ctx.exception.code, 404)
        finally:
            server.stop()


if __name__ == "__main__":
    unittest.main()
