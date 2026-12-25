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

    def test_render_outputs_tmp_style_card_with_marker_and_footer(self):
        data = render_player_map(self.profile())
        self.assertTrue(data.startswith(b"\xff\xd8"))
        self.assertGreater(len(data), 50_000)
        image = Image.open(BytesIO(data)).convert("RGB")
        self.assertEqual(image.size, OUTPUT_SIZE)
        self.assertEqual(image.size, (1440, 1000))
        # Target green marker near the centre of the 848px map area.
        green = 0
        for y in range(390, 460):
            for x in range(690, 750):
                r, g, b = image.getpixel((x, y))
                if g > 140 and r < 100 and b < 100:
                    green += 1
        self.assertGreater(green, 100)
        # Dark footer, accent bar and light text pixels.
        self.assertLess(sum(image.getpixel((700, 990))), 120)
        accent = image.getpixel((1408, 900))
        self.assertGreater(accent[1], 150)
        self.assertLess(accent[0], 130)
        light = sum(1 for x in range(150, 900) if sum(image.getpixel((x, 895))) > 450)
        self.assertGreater(light, 20)

    def test_other_server_players_are_drawn_as_blue_dots(self):
        base = Image.open(BytesIO(render_player_map(self.profile()))).convert("RGB")
        people = [{"name": "Somebody Else", "x": 10000.0, "z": 15000.0}]
        image = Image.open(BytesIO(render_player_map(self.profile(), people))).convert("RGB")
        self.assertEqual(image.size, OUTPUT_SIZE)
        blue = 0
        for y in range(380, 470):
            for x in range(560, 680):
                r, g, b = image.getpixel((x, y))
                if b > 200 and r < 80 and g < 190:
                    blue += 1
        self.assertGreater(blue, 100)
        self.assertEqual(base.size, image.size)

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
