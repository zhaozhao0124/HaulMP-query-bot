"""Render a HaulMP player-location card (1440x1000).

Map area: ETS2 map artwork with blue dots for other online players on the same
server and a green dot for the queried player.
Footer: placeholder avatar, player name, server status and country/city.
"""

from __future__ import annotations

import re
from io import BytesIO
from pathlib import Path
from typing import Any, Iterable

from .locations import city_zh, country_zh
from .models import HaulMpProfile
from .names import name_key

MAP_IMAGE_PATH = Path(__file__).resolve().parent / "assets" / "map-ets2.jpg"
FONT_PATH = Path(__file__).resolve().parent / "assets" / "NotoSansSC-VF.ttf"

# Same ETS2 world-coordinate bounds used by the greenleaf activity platform.
MAP_BOUNDS = (-100000.0, -124000.0, 89000.0, 92000.0)  # x1, z1, x2, z2
OUTPUT_SIZE = (1440, 1000)
MAP_HEIGHT = 848
FOOTER_HEIGHT = OUTPUT_SIZE[1] - MAP_HEIGHT
CROP_SIZE = (720, 424)

BLUE = (21, 140, 251)
TARGET_GREEN = (28, 183, 21)
ACCENT_GREEN = (84, 211, 84)

SERVER_IDS = {
    "Europe 1": "europe1",
    "Traffic 1": "traffic",
    "Events": "events",
}

_base_map = None


class MapRenderError(Exception):
    pass


def official_map_url(profile: HaulMpProfile) -> str:
    """Official live-map link centered on the player's coordinates."""
    server_id = SERVER_IDS.get(profile.server_name, "europe1")
    x = profile.game_x if profile.game_x is not None else 0.0
    z = profile.game_z if profile.game_z is not None else 0.0
    return f"https://map.haulmp.com/?server={server_id}&x={x:.1f}&z={z:.1f}"


def _pillow():
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError as exc:  # pragma: no cover - depends on deployment image
        raise MapRenderError("缺少 Pillow 图片库，请更新依赖并重新构建 Docker 镜像") from exc
    return Image, ImageDraw, ImageFont


def _load_base_map():
    global _base_map
    if _base_map is None:
        Image, _, _ = _pillow()
        try:
            with Image.open(MAP_IMAGE_PATH) as source:
                _base_map = source.convert("RGB")
        except Exception as exc:
            raise MapRenderError(f"读取地图底图失败: {exc}") from exc
    return _base_map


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
    top_color = (13, 26, 27)
    bottom_color = (6, 15, 16)
    for y in range(FOOTER_HEIGHT):
        ratio = y / max(1, FOOTER_HEIGHT - 1)
        color = tuple(round(top_color[i] + (bottom_color[i] - top_color[i]) * ratio) for i in range(3))
        footer_draw.line([(0, y), (width, y)], fill=(*color, 255))
    footer_draw.line([(0, 0), (width, 0)], fill=(30, 50, 47, 255))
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


def render_player_map(profile: HaulMpProfile, players: Iterable[dict[str, Any]] | None = None) -> bytes:
    """Return a JPEG location card for an online player.

    ``players`` may contain all live players from the same server; other
    players are drawn as blue dots and the queried player as a green dot.
    """
    if profile.game_x is None or profile.game_z is None:
        raise MapRenderError("未获取到玩家地图坐标")

    Image, ImageDraw, _ = _pillow()
    try:
        base = _load_base_map()
    except MapRenderError:
        raise
    width, height = base.size
    x1, z1, x2, z2 = MAP_BOUNDS
    px = (float(profile.game_x) - x1) / (x2 - x1) * width
    py = (float(profile.game_z) - z1) / (z2 - z1) * height
    if not (0 <= px < width and 0 <= py < height):
        raise MapRenderError("玩家位置超出当前地图截图范围")

    crop_width = min(CROP_SIZE[0], width)
    crop_height = min(CROP_SIZE[1], height)
    left = max(0, min(width - crop_width, int(round(px - crop_width / 2))))
    top = max(0, min(height - crop_height, int(round(py - crop_height / 2))))

    map_width = OUTPUT_SIZE[0]
    map_height = MAP_HEIGHT
    map_image = base.crop((left, top, left + crop_width, top + crop_height)).resize(
        (map_width, map_height), Image.Resampling.LANCZOS
    ).convert("RGBA")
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
        except (TypeError, ValueError):
            continue
        other_px = (other_x - x1) / (x2 - x1) * width
        other_py = (other_z - z1) / (z2 - z1) * height
        out_x = (other_px - left) * map_width / crop_width
        out_y = (other_py - top) * map_height / crop_height
        if out_x < blue_radius or out_x > map_width - blue_radius:
            continue
        if out_y < blue_radius or out_y > map_height - blue_radius:
            continue
        canvas.paste(blue_dot, (int(round(out_x - blue_radius)), int(round(out_y - blue_radius))), blue_dot)

    cx = (px - left) * map_width / crop_width
    cy = (py - top) * map_height / crop_height
    target_dot = _dot(26, TARGET_GREEN)
    target_radius = target_dot.width / 2
    canvas.paste(target_dot, (int(round(cx - target_radius)), int(round(cy - target_radius))), target_dot)

    _draw_footer(canvas, profile)

    buffer = BytesIO()
    canvas.convert("RGB").save(buffer, format="JPEG", quality=90, optimize=True, progressive=True)
    return buffer.getvalue()
