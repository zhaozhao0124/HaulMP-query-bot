import math
import unittest
from io import BytesIO
from unittest.mock import patch

from PIL import Image

from hmp_bot.map_render import (
    MAP_HEIGHT,
    OUTPUT_SIZE,
    TILE_EXTENT,
    TILE_PIXELS,
    MapRenderError,
    _game_to_lnglat,
    _view_range,
    _world_pixel,
    render_player_map,
)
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

    def render(self, profile=None, players=None, decoded=None):
        profile = profile or self.profile()
        left, top, tx0, tx1, ty0, ty1 = _view_range(profile)
        with patch(
            "hmp_bot.map_render._load_view_data",
            return_value=(left, top, decoded if decoded is not None else {}),
        ):
            return render_player_map(profile, players)

    def test_game_to_lnglat_matches_official_lcc(self):
        lon, lat = _game_to_lnglat(-5955.3, 2765.4)  # Frankfurt area
        self.assertAlmostEqual(lon, 8.71321256, places=4)
        self.assertAlmostEqual(lat, 50.07107467, places=4)
        lon, lat = _game_to_lnglat(41445.3, -93387.3)  # Rovaniemi
        self.assertAlmostEqual(lon, 25.7873806, places=4)
        self.assertAlmostEqual(lat, 66.73243666, places=4)

    def test_render_outputs_tmp_style_card_with_marker_and_footer(self):
        data = self.render()
        self.assertTrue(data.startswith(b"\xff\xd8"))
        self.assertGreater(len(data), 8_000)
        image = Image.open(BytesIO(data)).convert("RGB")
        self.assertEqual(image.size, OUTPUT_SIZE)
        self.assertEqual(image.size, (1440, 1000))
        # Target green marker at the centre of the 848px map area.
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

    def test_official_tile_road_is_projected_through_player_center(self):
        profile = self.profile()
        left, top, tx0, tx1, ty0, ty1 = _view_range(profile)
        center_wx = left + OUTPUT_SIZE[0] / 2
        center_wy = top + MAP_HEIGHT / 2
        tx = math.floor(center_wx / TILE_PIXELS)
        ty = math.floor(center_wy / TILE_PIXELS)
        local_x = (center_wx - tx * TILE_PIXELS) * TILE_EXTENT / TILE_PIXELS
        local_y = (center_wy - ty * TILE_PIXELS) * TILE_EXTENT / TILE_PIXELS
        feature = {
            "properties": {"type": "road", "roadType": "divided", "hidden": False},
            "geometry": {
                "type": "LineString",
                "coordinates": [[0, local_y], [TILE_EXTENT, local_y]],
            },
        }
        decoded = {("tiles", tx, ty): {"ets2": {"features": [feature]}}}
        image = Image.open(BytesIO(self.render(decoded=decoded))).convert("RGB")
        # A horizontal road crosses the player's centre; sample 40px to a side.
        sx = int(OUTPUT_SIZE[0] / 2 + 40) if local_x < TILE_EXTENT / 2 else int(OUTPUT_SIZE[0] / 2 - 40)
        self.assertGreater(sum(image.getpixel((sx, int(MAP_HEIGHT / 2)))), 350)
        self.assertLess(sum(image.getpixel((5, 5))), 200)

    def test_other_server_players_are_drawn_as_blue_dots(self):
        profile = self.profile()
        left, top, tx0, tx1, ty0, ty1 = _view_range(profile)
        other_wx, other_wy = _world_pixel(15050.0, 15000.0)
        ox, oy = other_wx - left, other_wy - top
        people = [{"name": "Somebody Else", "x": 15050.0, "z": 15000.0}]
        image = Image.open(BytesIO(self.render(profile, people))).convert("RGB")
        self.assertEqual(image.size, OUTPUT_SIZE)
        blue = 0
        for y in range(max(0, int(oy) - 30), min(MAP_HEIGHT, int(oy) + 30)):
            for x in range(max(0, int(ox) - 30), min(OUTPUT_SIZE[0], int(ox) + 30)):
                r, g, b = image.getpixel((x, y))
                if b > 200 and r < 80 and g < 190:
                    blue += 1
        self.assertGreater(blue, 50)

    def test_render_requires_coordinates(self):
        with self.assertRaises(MapRenderError):
            render_player_map(self.profile(game_x=None))

    def test_view_rejects_position_outside_map(self):
        with self.assertRaises(MapRenderError):
            _view_range(self.profile(game_x=600000.0, game_z=0.0))


if __name__ == "__main__":
    unittest.main()
