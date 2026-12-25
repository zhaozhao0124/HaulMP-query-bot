"""Render a player-location image using the bundled ETS2 map artwork."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

from .models import HaulMpProfile

MAP_IMAGE_PATH = Path(__file__).resolve().parent / "assets" / "map-ets2.jpg"

# Same ETS2 world-coordinate bounds used by the greenleaf activity platform.
MAP_BOUNDS = (-100000.0, -124000.0, 89000.0, 92000.0)  # x1, z1, x2, z2
OUTPUT_SIZE = (1200, 720)
CROP_SIZE = (600, 360)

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
        from PIL import Image, ImageDraw
    except ImportError as exc:  # pragma: no cover - depends on deployment image
        raise MapRenderError("缺少 Pillow 图片库，请更新依赖并重新构建 Docker 镜像") from exc
    return Image, ImageDraw


def _load_base_map():
    global _base_map
    if _base_map is None:
        Image, _ = _pillow()
        try:
            with Image.open(MAP_IMAGE_PATH) as source:
                _base_map = source.convert("RGB")
        except Exception as exc:
            raise MapRenderError(f"读取地图底图失败: {exc}") from exc
    return _base_map


def render_player_map(profile: HaulMpProfile) -> bytes:
    """Return a JPEG map screenshot with a marker at the player's position."""
    if profile.game_x is None or profile.game_z is None:
        raise MapRenderError("未获取到玩家地图坐标")

    Image, ImageDraw = _pillow()
    base = _load_base_map()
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

    out_w, out_h = OUTPUT_SIZE
    image = base.crop((left, top, left + crop_width, top + crop_height)).resize(
        (out_w, out_h), Image.Resampling.LANCZOS
    ).convert("RGBA")
    cx = (px - left) * out_w / crop_width
    cy = (py - top) * out_h / crop_height

    # Soft halo behind a high-contrast target marker.
    overlay = Image.new("RGBA", (out_w, out_h), (0, 0, 0, 0))
    halo = ImageDraw.Draw(overlay)
    halo.ellipse((cx - 52, cy - 52, cx + 52, cy + 52), fill=(239, 68, 68, 28))
    halo.ellipse((cx - 40, cy - 40, cx + 40, cy + 40), fill=(239, 68, 68, 55))
    halo.ellipse((cx - 34, cy - 34, cx + 34, cy + 34), fill=(8, 14, 11, 180))
    image = Image.alpha_composite(image, overlay)

    draw = ImageDraw.Draw(image)
    draw.ellipse((cx - 27, cy - 27, cx + 27, cy + 27), fill=(255, 255, 255, 255))
    draw.ellipse((cx - 20, cy - 20, cx + 20, cy + 20), fill=(220, 38, 38, 255))
    draw.ellipse((cx - 5, cy - 5, cx + 5, cy + 5), fill=(255, 255, 255, 255))

    buffer = BytesIO()
    image.convert("RGB").save(buffer, format="JPEG", quality=88, optimize=True, progressive=True)
    return buffer.getvalue()
