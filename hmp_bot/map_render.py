"""Render a HaulMP player-location card (1440x1000) from official vector tiles.

The map is drawn from the same public vector tiles and LCC projection used by
the official map at https://map.haulmp.com — no static schematic base map.
Other online players on the same server are blue dots; the queried player is
the green dot. The footer shows avatar placeholder, name, server and location.
"""

from __future__ import annotations

import http.client
import math
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from typing import Any, Iterable

from .locations import city_zh, country_zh
from .models import HaulMpProfile
from .names import name_key

FONT_PATH = Path(__file__).resolve().parent / "assets" / "NotoSansSC-VF.ttf"

OUTPUT_SIZE = (1440, 1000)
MAP_HEIGHT = 848
FOOTER_HEIGHT = OUTPUT_SIZE[1] - MAP_HEIGHT
TILE_ZOOM = 13
TILE_PIXELS = 512
TILE_EXTENT = 4096
SUPERSAMPLE = 2
TILE_KINDS = ("tiles", "buildings")
TILE_WORKERS = 12

BLUE = (21, 140, 251)
TARGET_GREEN = (28, 183, 21)
ACCENT_GREEN = (84, 211, 84)

# Official map palette, sampled from the live map at zoom 13.
MAP_BACKGROUND = (40, 48, 56)
ROAD_FILL = (174, 187, 195)
ROAD_CASING = (22, 30, 38)
AREA_COLORS = {
    0: (181, 162, 111),
    1: (69, 72, 73),
    2: (53, 57, 58),
    3: (53, 74, 62),
    4: (128, 57, 44),
    5: (80, 129, 81),
    6: (52, 74, 102),
    7: (184, 162, 82),
    8: (102, 82, 125),
}
BUILDING_COLORS = {
    "r": ((69, 75, 79), (84, 90, 94)),
    "c": ((67, 75, 85), (83, 92, 104)),
    "i": ((67, 73, 76), (81, 88, 92)),
    "l": ((76, 73, 69), (92, 88, 82)),
}

# Widths from the official style's zoom interpolation expressions at zoom 13.
ROAD_WIDTH = 0.546 * (21.84 / 0.546) ** ((TILE_ZOOM - 3) / (14 - 3))
ROAD_CASING_WIDTH = 0.7 * (28 / 0.7) ** ((TILE_ZOOM - 3) / (14 - 3))

_transformer = None
_transformer_lock = threading.Lock()
_tile_cache: dict[tuple[str, int, int], bytes] = {}
_tile_cache_lock = threading.Lock()
_http_local = threading.local()
_executor = None
_executor_lock = threading.Lock()


class MapRenderError(Exception):
    pass


def _pillow():
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError as exc:  # pragma: no cover - depends on deployment image
        raise MapRenderError("缺少 Pillow 图片库，请更新依赖并重新构建 Docker 镜像") from exc
    return Image, ImageDraw, ImageFont


def _get_transformer():
    global _transformer
    if _transformer is None:
        with _transformer_lock:
            if _transformer is None:
                try:
                    from pyproj import Transformer
                except ImportError as exc:  # pragma: no cover
                    raise MapRenderError(
                        "缺少 pyproj 地图投影库，请更新依赖并重新构建 Docker 镜像"
                    ) from exc
                _transformer = Transformer.from_crs(
                    "+proj=lcc +R=6370997 +lat_1=37 +lat_2=65 +lat_0=50 +lon_0=15 +type=crs",
                    "EPSG:4326",
                    always_xy=True,
                )
    return _transformer


def _get_mvt():
    try:
        import mapbox_vector_tile
    except ImportError as exc:  # pragma: no cover
        raise MapRenderError(
            "缺少 mapbox-vector-tile 地图瓦片库，请更新依赖并重新构建 Docker 镜像"
        ) from exc
    return mapbox_vector_tile


def _game_to_lnglat(x: float, z: float) -> tuple[float, float]:
    """Convert HaulMP game coordinates to longitude/latitude.

    Mirrors the official map's ``_g`` regional remap and proj4js Lambert
    conformal conic inverse (R=6370997, standard parallels 37/65N, origin 50N).
    """
    x = float(x)
    z = float(z)
    # Iceland / Winterland special map region, same remap as the official map.
    if -164000 <= x < -156000 and 120000 <= z < 128000:
        x += 60612.0
        z -= 106504.0
    ix = math.floor(x / 4000)
    iz = math.floor(z / 4000)
    a = x - 16660.0
    s = z - 4150.0
    if ix <= -8 and iz <= -2 and iz > -20 and not (ix == -8 and iz == -2):
        a = (a - 15550.0) * 0.75
        s = (s - 2750.0) * 0.75
    angle = 6370997.0 * math.pi / 180.0
    lon, lat = _get_transformer().transform(
        a * 0.0001729241463 * angle,
        s * -0.000171570875 * angle,
    )
    if not (math.isfinite(lon) and math.isfinite(lat)):
        raise MapRenderError("玩家位置超出当前地图范围")
    return float(lon), float(lat)


def _world_pixel(x: float, z: float) -> tuple[float, float]:
    """Game coordinate -> world pixels at zoom 13 using 512px tiles."""
    lon, lat = _game_to_lnglat(x, z)
    world_size = TILE_PIXELS * (1 << TILE_ZOOM)
    wx = (lon + 180.0) / 360.0 * world_size
    try:
        wy = (1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * world_size
    except (ValueError, OverflowError) as exc:
        raise MapRenderError("玩家位置超出当前地图范围") from exc
    return wx, wy


def _view_range(profile: HaulMpProfile) -> tuple[float, float, int, int, int, int]:
    if profile.game_x is None or profile.game_z is None:
        raise MapRenderError("未获取到玩家地图坐标")
    if abs(profile.game_x) > 500000 or abs(profile.game_z) > 500000:
        raise MapRenderError("玩家位置超出当前地图范围")
    wx, wy = _world_pixel(profile.game_x, profile.game_z)
    left = wx - OUTPUT_SIZE[0] / 2.0
    top = wy - MAP_HEIGHT / 2.0
    tx0 = math.floor(left / TILE_PIXELS)
    tx1 = math.floor((left + OUTPUT_SIZE[0] - 1) / TILE_PIXELS)
    ty0 = math.floor(top / TILE_PIXELS)
    ty1 = math.floor((top + MAP_HEIGHT - 1) / TILE_PIXELS)
    max_tile = (1 << TILE_ZOOM) - 1
    if tx0 < 0 or ty0 < 0 or tx1 > max_tile or ty1 > max_tile:
        raise MapRenderError("玩家位置超出当前地图范围")
    return left, top, tx0, tx1, ty0, ty1


def _get_executor():
    global _executor
    if _executor is None:
        with _executor_lock:
            if _executor is None:
                _executor = ThreadPoolExecutor(
                    max_workers=TILE_WORKERS, thread_name_prefix="hmp-map"
                )
    return _executor


def _download_tile(kind: str, x: int, y: int) -> bytes:
    path = f"/{kind}/{TILE_ZOOM}/{x}/{y}.pbf"
    last_error = None
    for attempt in range(3):
        conn = getattr(_http_local, "conn", None)
        if conn is None:
            conn = http.client.HTTPSConnection("map.haulmp.com", timeout=10, context=None)
            _http_local.conn = conn
        try:
            conn.request(
                "GET",
                path,
                headers={
                    "User-Agent": "HaulMP-query-bot/2.1",
                    "Accept": "application/x-protobuf",
                    "Connection": "keep-alive",
                },
            )
            response = conn.getresponse()
            data = response.read()
            if response.status == 200:
                return data
            last_error = OSError(f"HTTP {response.status}")
        except Exception as exc:  # network / TLS / reset
            last_error = exc
        try:
            conn.close()
        except Exception:
            pass
        _http_local.conn = None
        if attempt < 2:
            time.sleep(0.25 * (attempt + 1))
    raise MapRenderError("HaulMP 地图瓦片加载失败，请稍后再试") from last_error


def _fetch_tile(kind: str, x: int, y: int) -> bytes:
    key = (kind, x, y)
    with _tile_cache_lock:
        cached = _tile_cache.get(key)
    if cached is not None:
        return cached
    raw = _download_tile(kind, x, y)
    with _tile_cache_lock:
        _tile_cache[key] = raw
    return raw


def _fetch_decoded_tiles(tx0: int, tx1: int, ty0: int, ty1: int) -> dict:
    jobs = [
        (kind, tx, ty)
        for kind in TILE_KINDS
        for tx in range(tx0, tx1 + 1)
        for ty in range(ty0, ty1 + 1)
    ]
    executor = _get_executor()
    futures = [executor.submit(_fetch_tile, *job) for job in jobs]
    raws = [future.result() for future in futures]
    mvt = _get_mvt()
    decoded = {}
    for job, raw in zip(jobs, raws):
        if len(raw) < 20:
            decoded[job] = {}
            continue
        try:
            decoded[job] = mvt.decode(raw, default_options={"y_coord_down": True})
        except Exception as exc:
            raise MapRenderError("HaulMP 地图瓦片解析失败，请稍后再试") from exc
    return decoded


def _load_view_data(profile: HaulMpProfile):
    left, top, tx0, tx1, ty0, ty1 = _view_range(profile)
    decoded = _fetch_decoded_tiles(tx0, tx1, ty0, ty1)
    return left, top, decoded


def _load_font(size: int, weight: str = "Regular"):
    _, _, ImageFont = _pillow()
    try:
        font = ImageFont.truetype(str(FONT_PATH), size)
    except Exception as exc:
        raise MapRenderError(f"读取中文字体失败: {exc}") from exc
    try:
        font.set_variation_by_name(weight)
    except Exception:
        pass
    return font


def _ellipsize(draw, text: str, font, max_width: float) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    if draw.textlength(text, font=font) <= max_width:
        return text
    shortened = text
    while shortened and draw.textlength(shortened + "…", font=font) > max_width:
        shortened = shortened[:-1]
    return (shortened.rstrip() or text[:1]) + "…"


def _fit_font(draw, text: str, size: int, min_size: int, weight: str, max_width: float):
    current = size
    while current > min_size and draw.textlength(text, font=_load_font(current, weight)) > max_width:
        current -= 2
    return _load_font(current, weight)


def _dot(diameter: int, fill: tuple[int, int, int]):
    """Create an antialiased dot sprite with a dark outline."""
    Image, ImageDraw, _ = _pillow()
    scale = 4
    side = diameter * scale
    image = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((0, 0, side - 1, side - 1), fill=(10, 18, 24, 255))
    inset = 3 * scale
    draw.ellipse((inset, inset, side - 1 - inset, side - 1 - inset), fill=(*fill, 255))
    return image.resize((diameter, diameter), Image.Resampling.LANCZOS)


def _paste_avatar(canvas, left: int, top: int, size: int = 92) -> None:
    Image, ImageDraw, _ = _pillow()
    scale = 2
    side = size * scale
    avatar = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    draw = ImageDraw.Draw(avatar)
    draw.ellipse((0, 0, side - 1, side - 1), fill=(119, 121, 122, 255))
    draw.ellipse(
        (int(side * 0.34), int(side * 0.19), int(side * 0.66), int(side * 0.51)),
        fill=(88, 92, 94, 255),
    )
    draw.ellipse(
        (int(side * 0.13), int(side * 0.58), int(side * 0.87), int(side * 1.19)),
        fill=(88, 92, 94, 255),
    )
    mask = Image.new("L", (side, side), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, side - 1, side - 1), fill=255)
    avatar.putalpha(mask)
    avatar = avatar.resize((size, size), Image.Resampling.LANCZOS)
    canvas.paste(avatar, (left, top), avatar)


def _draw_footer(canvas, profile: HaulMpProfile) -> None:
    Image, ImageDraw, _ = _pillow()
    width = OUTPUT_SIZE[0]
    footer = Image.new("RGBA", (width, FOOTER_HEIGHT), (0, 0, 0, 255))
    footer_draw = ImageDraw.Draw(footer)
    top_color = (17, 30, 42)
    bottom_color = (9, 20, 28)
    for y in range(FOOTER_HEIGHT):
        ratio = y / max(1, FOOTER_HEIGHT - 1)
        color = tuple(round(top_color[i] + (bottom_color[i] - top_color[i]) * ratio) for i in range(3))
        footer_draw.line([(0, y), (width, y)], fill=(*color, 255))
    footer_draw.line([(0, 0), (width, 0)], fill=(38, 58, 74, 255))
    canvas.paste(footer, (0, MAP_HEIGHT))

    draw = ImageDraw.Draw(canvas)
    _paste_avatar(canvas, 36, MAP_HEIGHT + 30)

    name_font = _load_font(34, "Bold")
    name = _ellipsize(draw, profile.name or profile.handle or "未知玩家", name_font, 720)
    draw.text((160, MAP_HEIGHT + 48), name, font=name_font, fill=(244, 247, 246, 255), anchor="lm")

    subtitle = f"{profile.server_name or '未知服务器'} 游戏中"
    subtitle_font = _fit_font(draw, subtitle, 27, 20, "Regular", 720)
    draw.text((160, MAP_HEIGHT + 100), subtitle, font=subtitle_font, fill=(198, 207, 204, 255), anchor="lm")

    country = country_zh(profile.location_country) or str(profile.location_country or "").strip() or "未知国家"
    city = city_zh(profile.location_city) or str(profile.location_city or "").strip() or "未知位置"
    country_font = _fit_font(draw, country, 29, 20, "Bold", 440)
    city_font = _fit_font(draw, city, 27, 18, "Regular", 440)
    draw.text((width - 60, MAP_HEIGHT + 46), country, font=country_font, fill=(244, 247, 246, 255), anchor="rm")
    draw.text((width - 60, MAP_HEIGHT + 100), city, font=city_font, fill=(198, 207, 204, 255), anchor="rm")

    # Same accent bar as the TMP query bot card.
    draw.rectangle((width - 36, MAP_HEIGHT + 20, width - 28, MAP_HEIGHT + 131), fill=(*ACCENT_GREEN, 255))


def _iter_lines(geometry: dict) -> list:
    gtype = geometry.get("type")
    coords = geometry.get("coordinates") or []
    if gtype == "LineString":
        return [coords]
    if gtype == "MultiLineString":
        return coords
    return []


def _iter_polygons(geometry: dict) -> list:
    gtype = geometry.get("type")
    coords = geometry.get("coordinates") or []
    if gtype == "Polygon":
        return [coords]
    if gtype == "MultiPolygon":
        return coords
    return []


def _area_color(props: dict) -> tuple[int, int, int]:
    try:
        index = int(props.get("color", 1))
    except (TypeError, ValueError):
        index = 1
    return AREA_COLORS.get(index, AREA_COLORS[1])


def _building_color(props: dict) -> tuple[int, int, int]:
    pair = BUILDING_COLORS.get(str(props.get("c") or "i"), BUILDING_COLORS["i"])
    try:
        height = float(props.get("height") or 0)
    except (TypeError, ValueError):
        height = 0.0
    t = max(0.0, min(1.0, (height - 58.8) / (490.0 - 58.8)))
    return tuple(round(pair[0][i] + (pair[1][i] - pair[0][i]) * t) for i in range(3))


def _draw_tile_map(profile: HaulMpProfile):
    """Draw the vector map at 2x resolution and return (1x RGBA canvas, left, top)."""
    Image, ImageDraw, _ = _pillow()
    left, top, decoded = _load_view_data(profile)
    width = OUTPUT_SIZE[0]
    height = MAP_HEIGHT
    scale = SUPERSAMPLE
    canvas = Image.new("RGB", (width * scale, height * scale), MAP_BACKGROUND)
    draw = ImageDraw.Draw(canvas)
    tile_px = TILE_PIXELS * scale
    px_per_unit = tile_px / TILE_EXTENT

    def point(tx: int, ty: int, coord) -> tuple[float, float]:
        return (
            (tx * TILE_PIXELS - left) * scale + coord[0] * px_per_unit,
            (ty * TILE_PIXELS - top) * scale + coord[1] * px_per_unit,
        )

    def polygon(tx: int, ty: int, geometry: dict, color, outline=None):
        for rings in _iter_polygons(geometry):
            if not rings:
                continue
            points = [point(tx, ty, coord) for coord in rings[0]]
            if len(points) >= 3:
                draw.polygon(points, fill=color, outline=outline)

    # areas / prefabs from the game tile layer
    for (kind, tx, ty), data in decoded.items():
        if kind != "tiles":
            continue
        for feature in data.get("ets2", {}).get("features", []):
            props = feature.get("properties", {})
            if props.get("type") in ("mapArea", "prefab"):
                polygon(tx, ty, feature["geometry"], _area_color(props))

    # building footprints (colored by type and height like the official style)
    for (kind, tx, ty), data in decoded.items():
        if kind != "buildings":
            continue
        for feature in data.get("buildings", {}).get("features", []):
            props = feature.get("properties", {})
            polygon(tx, ty, feature["geometry"], _building_color(props), (43, 52, 57))

    # official road rendering: one casing pass + one fill pass at zoom 13
    for fill_pass in (False, True):
        line_color = ROAD_FILL if fill_pass else ROAD_CASING
        line_width = max(1, int(round((ROAD_WIDTH if fill_pass else ROAD_CASING_WIDTH) * scale)))
        for (kind, tx, ty), data in decoded.items():
            if kind != "tiles":
                continue
            for feature in data.get("ets2", {}).get("features", []):
                props = feature.get("properties", {})
                if props.get("type") != "road" or props.get("hidden") is True:
                    continue
                for line in _iter_lines(feature["geometry"]):
                    points = [point(tx, ty, coord) for coord in line]
                    if len(points) >= 2:
                        draw.line(points, fill=line_color, width=line_width, joint="curve")

    map_image = canvas.resize((width, height), Image.Resampling.LANCZOS).convert("RGBA")
    return map_image, left, top


def render_player_map(profile: HaulMpProfile, players: Iterable[dict[str, Any]] | None = None) -> bytes:
    """Return a JPEG location card for an online player.

    ``players`` may contain live players from the same server; other players
    in the view are drawn as blue dots and the queried player as a green dot.
    """
    if profile.game_x is None or profile.game_z is None:
        raise MapRenderError("未获取到玩家地图坐标")

    Image, ImageDraw, _ = _pillow()
    map_image, left, top = _draw_tile_map(profile)
    canvas = Image.new("RGBA", OUTPUT_SIZE, (0, 0, 0, 255))
    canvas.paste(map_image, (0, 0))

    targets = {name_key(profile.name), name_key(profile.handle)}
    blue_dot = _dot(22, BLUE)
    blue_radius = blue_dot.width / 2
    for row in players or []:
        if not isinstance(row, dict):
            continue
        if name_key(str(row.get("name") or "")) in targets:
            continue
        try:
            other_x = float(row.get("x"))
            other_z = float(row.get("z"))
            other_wx, other_wy = _world_pixel(other_x, other_z)
        except (TypeError, ValueError, MapRenderError):
            continue
        out_x = other_wx - left
        out_y = other_wy - top
        if out_x < blue_radius or out_x > OUTPUT_SIZE[0] - blue_radius:
            continue
        if out_y < blue_radius or out_y > MAP_HEIGHT - blue_radius:
            continue
        canvas.paste(blue_dot, (int(round(out_x - blue_radius)), int(round(out_y - blue_radius))), blue_dot)

    target_dot = _dot(26, TARGET_GREEN)
    target_radius = target_dot.width / 2
    canvas.paste(
        target_dot,
        (int(round(OUTPUT_SIZE[0] / 2 - target_radius)), int(round(MAP_HEIGHT / 2 - target_radius))),
        target_dot,
    )

    _draw_footer(canvas, profile)

    buffer = BytesIO()
    canvas.convert("RGB").save(buffer, format="JPEG", quality=90, optimize=True, progressive=True)
    return buffer.getvalue()
