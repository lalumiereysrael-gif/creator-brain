"""
Agent 9 — Thumbnail Generator
Branded YouTube thumbnail using Pillow + optional Pexels background image.
"""

import io
import os
import requests
from pathlib import Path
from typing import List, Optional

from PIL import Image, ImageDraw, ImageFont


PEXELS_IMAGE_API = "https://api.pexels.com/v1/search"

_FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/ubuntu/Ubuntu-B.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
]


def _load_font(size: int) -> ImageFont.FreeTypeFont:
    for path in _FONT_CANDIDATES:
        try:
            return ImageFont.truetype(path, size)
        except (IOError, OSError):
            continue
    return ImageFont.load_default()


def _hex_to_rgb(hex_color: str) -> tuple:
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))


def _fetch_bg_image(keyword: str, width: int, height: int) -> Optional[Image.Image]:
    """Fetch a background image from Pexels and resize it."""
    api_key = os.environ.get("PEXELS_API_KEY", "")
    if not api_key:
        return None

    try:
        resp = requests.get(
            PEXELS_IMAGE_API,
            headers={"Authorization": api_key},
            params={"query": keyword, "per_page": 3, "orientation": "landscape"},
            timeout=10,
        )
        resp.raise_for_status()
        photos = resp.json().get("photos", [])
        if not photos:
            return None

        img_url = photos[0]["src"].get("large2x") or photos[0]["src"]["original"]
        raw = requests.get(img_url, timeout=30).content
        img = Image.open(io.BytesIO(raw)).convert("RGB")
        return img.resize((width, height), Image.LANCZOS)
    except Exception as e:
        print(f"[ThumbnailGen] Background fetch failed: {e}")
        return None


def generate_thumbnail(
    title: str,
    keywords: List[str],
    output_path: str,
    constitution: Optional[dict] = None,
    width: int = 1280,
    height: int = 720,
) -> str:
    """
    Generate a branded YouTube thumbnail (1280×720).

    Layout:
      - Pexels background image (darkened) or dark gradient
      - Accent bar top/bottom + left stripe
      - Title split across 2 lines (accent color + white)

    Args:
        title: Video title for the thumbnail text.
        keywords: Used to fetch a relevant background image.
        output_path: Where to save the JPEG.
        constitution: Brand constitution dict for colors.
        width/height: Output dimensions.

    Returns:
        output_path on success.
    """
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)

    # Brand colors
    if constitution:
        palette       = constitution.get("color_palette", {})
        bg_hex        = palette.get("primary",    "#0A0A0A")
        accent_hex    = palette.get("accent",     "#00FFB2")
        text_hex      = palette.get("text_light", "#F0F0F0")
        highlight_hex = palette.get("highlight",  "#FF6B35")
    else:
        bg_hex        = "#0A0A0A"
        accent_hex    = "#00FFB2"
        text_hex      = "#F0F0F0"
        highlight_hex = "#FF6B35"

    bg_rgb        = _hex_to_rgb(bg_hex)
    accent_rgb    = _hex_to_rgb(accent_hex)
    text_rgb      = _hex_to_rgb(text_hex)
    shadow_rgb    = (0, 0, 0)

    # ── Background ────────────────────────────────────────────────────────────
    keyword = keywords[0] if keywords else "technology"
    bg_img  = _fetch_bg_image(keyword, width, height)

    if bg_img:
        # Darken the photo with a semi-transparent overlay
        overlay = Image.new("RGBA", (width, height), (10, 10, 10, 190))
        img = bg_img.convert("RGBA")
        img = Image.alpha_composite(img, overlay).convert("RGB")
    else:
        # Dark gradient background
        img = Image.new("RGB", (width, height), bg_rgb)
        draw_bg = ImageDraw.Draw(img)
        for y in range(height):
            ratio = y / height
            r = int(bg_rgb[0] + (26 - bg_rgb[0]) * ratio)
            g = int(bg_rgb[1] + (26 - bg_rgb[1]) * ratio)
            b = int(bg_rgb[2] + (46 - bg_rgb[2]) * ratio)
            draw_bg.line([(0, y), (width, y)], fill=(r, g, b))

    draw = ImageDraw.Draw(img)

    # ── Brand chrome ──────────────────────────────────────────────────────────
    draw.rectangle([(0, 0),          (width, 10)],     fill=accent_rgb)
    draw.rectangle([(0, height - 10), (width, height)], fill=accent_rgb)
    draw.rectangle([(0, 0),          (8, height)],     fill=accent_rgb)

    # ── Title text ────────────────────────────────────────────────────────────
    # Split into 2 lines (first half = accent, second half = white)
    words = title.upper().split()
    mid   = max(1, len(words) // 2)
    line1 = " ".join(words[:mid])
    line2 = " ".join(words[mid:])

    font_l = _load_font(90)
    font_s = _load_font(62)
    shadow = 4

    def draw_text_centered(text, font, color, y):
        bbox = draw.textbbox((0, 0), text, font=font)
        w = bbox[2] - bbox[0]
        x = (width - w) // 2
        # Shadow
        draw.text((x + shadow, y + shadow), text, font=font, fill=shadow_rgb)
        # Main text
        draw.text((x, y), text, font=font, fill=color)

    y_center = height // 2
    draw_text_centered(line1, font_l, accent_rgb, y_center - 100)
    draw_text_centered(line2, font_s, text_rgb,   y_center + 10)

    # ── Save ─────────────────────────────────────────────────────────────────
    img.save(output_path, "JPEG", quality=95)
    print(f"[ThumbnailGen] Saved: {output_path}")
    return output_path


# ── CLI ───────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import sys

    title    = " ".join(sys.argv[1:]) if len(sys.argv) > 1 else "How I Automated My Entire Workflow"
    keywords = ["automation", "workflow", "technology"]
    generate_thumbnail(title, keywords, "/tmp/test_thumbnail.jpg")
    print("Saved to /tmp/test_thumbnail.jpg")
