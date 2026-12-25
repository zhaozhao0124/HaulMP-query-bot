import unittest
from io import BytesIO

from PIL import Image

from hmp_bot.map_render import OUTPUT_SIZE, MapRenderError, official_map_url, render_player_map
from hmp_bot.models import HaulMpProfile


class MapRenderTests(unittest.TestCase):
    def profile(self, **changes):
        values = dict(
            handle="kyyz",
            name="kyyz",
            server_name="Traffic 1",
            game_x=15000.0,
            game_z=15000.0,
        )
        values.update(changes)
        return HaulMpProfile(**values)

    def test_render_outputs_jpeg_with_marker_at_player_position(self):
        data = render_player_map(self.profile())
        self.assertTrue(data.startswith(b"\xff\xd8"))
        self.assertGreater(len(data), 10_000)
        image = Image.open(BytesIO(data)).convert("RGB")
        self.assertEqual(image.size, OUTPUT_SIZE)
        cx, cy = OUTPUT_SIZE[0] // 2, OUTPUT_SIZE[1] // 2
        r, g, b = image.getpixel((cx, cy))
        self.assertGreater(r, 220)
        self.assertGreater(g, 220)
        self.assertGreater(b, 220)
        r, g, b = image.getpixel((cx + 12, cy))
        self.assertGreater(r, 170)
        self.assertLess(g, 110)
        self.assertLess(b, 110)

    def test_render_requires_coordinates(self):
        with self.assertRaises(MapRenderError):
            render_player_map(self.profile(game_x=None))

    def test_render_rejects_position_outside_map(self):
        with self.assertRaises(MapRenderError):
            render_player_map(self.profile(game_x=300000.0, game_z=0.0))

    def test_official_map_url(self):
        url = official_map_url(self.profile(game_x=123.45, game_z=-500.0))
        self.assertEqual(url, "https://map.haulmp.com/?server=traffic&x=123.5&z=-500.0")
        unknown = official_map_url(self.profile(server_name="自定义服"))
        self.assertTrue(unknown.startswith("https://map.haulmp.com/?server=europe1&"))


if __name__ == "__main__":
    unittest.main()
