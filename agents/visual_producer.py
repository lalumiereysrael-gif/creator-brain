"""
Agent 2 — World-Builder & Visual Producer
FFmpeg + PIL brand rendering pipeline.
"""

import os
import json
import shutil
import tempfile
from pathlib import Path
from typing import Optional

import ffmpeg

# ~/.local/bin/ffmpeg (static build) lacks drawtext; use system build which has libfreetype
_FFMPEG_BIN = "/usr/bin/ffmpeg"
from PIL import Image, ImageDraw, ImageFont


# ---------------------------------------------------------------------------
# Cut Clip
# ---------------------------------------------------------------------------

def cut_clip(
    src: str,
    start: float,
    end: float,
    out_path: str,
    re_encode: bool = False,
) -> str:
    """
    Cut a clip from src video between start and end seconds.

    Uses stream copy by default (fast, lossless). Set re_encode=True to
    force re-encoding (required before burn_caption for frame accuracy).

    Returns out_path on success.
    """
    duration = end - start
    if duration <= 0:
        raise ValueError(f"Invalid clip range: start={start}, end={end}")

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)

    if re_encode:
        (
            ffmpeg
            .input(src, ss=start, t=duration)
            .output(
                out_path,
                vcodec="libx264",
                acodec="aac",
                video_bitrate="4M",
                audio_bitrate="192k",
                preset="fast",
            )
            .overwrite_output()
            .run(quiet=True, cmd=_FFMPEG_BIN)
        )
    else:
        (
            ffmpeg
            .input(src, ss=start, t=duration)
            .output(out_path, c="copy")
            .overwrite_output()
            .run(quiet=True, cmd=_FFMPEG_BIN)
        )

    print(f"[VisualProducer] Cut: {src} [{start}s→{end}s] → {out_path}")
    return out_path


# ---------------------------------------------------------------------------
# Burn Caption
# ---------------------------------------------------------------------------

def _wrap_text(text: str, max_chars: int) -> list[str]:
    """Word-wrap text to max_chars per line."""
    words = text.split()
    lines = []
    current = []
    current_len = 0

    for word in words:
        if current_len + len(word) + (1 if current else 0) <= max_chars:
            current.append(word)
            current_len += len(word) + (1 if len(current) > 1 else 0)
        else:
            if current:
                lines.append(" ".join(current))
            current = [word]
            current_len = len(word)

    if current:
        lines.append(" ".join(current))

    return lines


def burn_caption(
    clip_path: str,
    caption: str,
    font_path: Optional[str],
    out_path: str,
    font_size: int = 48,
    text_color: str = "#F0F0F0",
    stroke_color: str = "#0A0A0A",
    stroke_width: int = 3,
    max_chars_per_line: int = 42,
    uppercase: bool = True,
    position: str = "bottom_third",
) -> str:
    """
    Burn styled captions onto a clip using FFmpeg drawtext filter.

    Falls back to ffmpeg's built-in font if font_path is None or missing.
    Returns out_path on success.
    """
    if uppercase:
        caption = caption.upper()

    # Wrap text
    lines = _wrap_text(caption, max_chars_per_line)
    caption_text = "\n".join(lines)

    # Escape special chars for ffmpeg drawtext
    def _esc(s: str) -> str:
        return (
            s.replace("\\", "\\\\")
             .replace("'", "\\'")
             .replace(":", "\\:")
             .replace(",", "\\,")
             .replace("[", "\\[")
             .replace("]", "\\]")
        )

    escaped = _esc(caption_text)

    # Determine Y position
    if position == "bottom_third":
        y_expr = "(h*2/3)"
    elif position == "center":
        y_expr = "(h/2 - text_h/2)"
    else:
        y_expr = "(h - text_h - 60)"

    # Build drawtext filter
    font_arg = ""
    if font_path and Path(font_path).exists():
        font_arg = f"fontfile='{font_path}':"

    drawtext = (
        f"drawtext={font_arg}"
        f"text='{escaped}':"
        f"fontsize={font_size}:"
        f"fontcolor={text_color}:"
        f"borderw={stroke_width}:"
        f"bordercolor={stroke_color}:"
        f"x=(w-text_w)/2:"
        f"y={y_expr}:"
        f"line_spacing=8"
    )

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)

    (
        ffmpeg
        .input(clip_path)
        .output(
            out_path,
            vf=drawtext,
            vcodec="libx264",
            acodec="aac",
            video_bitrate="4M",
            audio_bitrate="192k",
            preset="fast",
        )
        .overwrite_output()
        .run(quiet=True, cmd=_FFMPEG_BIN)
    )

    print(f"[VisualProducer] Caption burned → {out_path}")
    return out_path


# ---------------------------------------------------------------------------
# Apply LUT
# ---------------------------------------------------------------------------

def apply_lut(
    clip_path: str,
    lut_path: Optional[str],
    out_path: str,
) -> str:
    """
    Apply a .cube LUT to a clip via FFmpeg lut3d filter.

    If lut_path is None or file doesn't exist, the clip is copied as-is
    (no colour grading applied). Returns out_path on success.
    """
    if not lut_path or not Path(lut_path).exists():
        print(f"[VisualProducer] No LUT — copying clip unchanged to {out_path}")
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(clip_path, out_path)
        return out_path

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)

    (
        ffmpeg
        .input(clip_path)
        .output(
            out_path,
            vf=f"lut3d='{lut_path}'",
            vcodec="libx264",
            acodec="aac",
            video_bitrate="4M",
            audio_bitrate="192k",
            preset="fast",
        )
        .overwrite_output()
        .run(quiet=True, cmd=_FFMPEG_BIN)
    )

    print(f"[VisualProducer] LUT applied ({Path(lut_path).name}) → {out_path}")
    return out_path


# ---------------------------------------------------------------------------
# Brand Overlay (PIL) — thumbnail / static frame branding
# ---------------------------------------------------------------------------

def render_brand_frame(
    width: int,
    height: int,
    text: str,
    constitution: dict,
    out_path: str,
) -> str:
    """
    Render a branded still frame (thumbnail overlay) using PIL.
    Uses brand_constitution color palette and font settings.
    """
    palette = constitution.get("color_palette", {})
    bg_color = palette.get("primary", "#0A0A0A")
    accent_color = palette.get("accent", "#00FFB2")
    text_color = palette.get("text_light", "#F0F0F0")
    font_name = constitution.get("font_name", "SpaceGrotesk-Bold")

    img = Image.new("RGB", (width, height), bg_color)
    draw = ImageDraw.Draw(img)

    # Accent bar at top
    draw.rectangle([(0, 0), (width, 8)], fill=accent_color)
    # Accent bar at bottom
    draw.rectangle([(0, height - 8), (width, height)], fill=accent_color)

    # Text (best-effort font loading)
    font_size = max(32, width // 20)
    try:
        font = ImageFont.truetype(font_name + ".ttf", font_size)
    except (IOError, OSError):
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", font_size)
        except (IOError, OSError):
            font = ImageFont.load_default()

    # Center text
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    x = (width - tw) // 2
    y = (height - th) // 2
    draw.text((x, y), text, font=font, fill=text_color)

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)
    print(f"[VisualProducer] Brand frame → {out_path}")
    return out_path


# ---------------------------------------------------------------------------
# Master Producer
# ---------------------------------------------------------------------------

def produce_clips(
    candidates: list[dict],
    src_video: str,
    constitution: dict,
    output_dir: str,
    font_path: Optional[str] = None,
    lut_path: Optional[str] = None,
) -> list[dict]:
    """
    Orchestrate cut → caption → LUT for every approved candidate clip.

    Each candidate must have: {start, end, text, score}
    Returns list of produced clip dicts with added 'output_path' key.

    Errors on individual clips are caught and logged — pipeline continues.
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    caption_style = constitution.get("caption_style", {})
    font_size = caption_style.get("font_size", 48)
    stroke_width = caption_style.get("stroke_width", 3)
    max_chars = caption_style.get("max_chars_per_line", 42)
    uppercase = caption_style.get("uppercase", True)

    produced = []

    for idx, clip in enumerate(candidates):
        clip_id = f"clip_{idx:03d}_{clip['start']:.0f}s"
        print(f"\n[VisualProducer] Processing {clip_id} (score={clip['score']})...")

        try:
            # Stage 1: Cut (re-encode for frame accuracy before drawtext)
            cut_path = str(output_dir / f"{clip_id}_cut.mp4")
            cut_clip(
                src=src_video,
                start=clip["start"],
                end=clip["end"],
                out_path=cut_path,
                re_encode=True,
            )

            # Stage 2: Burn caption
            caption_path = str(output_dir / f"{clip_id}_captioned.mp4")
            # Use first 120 chars of text as caption
            caption_text = clip["text"][:120]
            burn_caption(
                clip_path=cut_path,
                caption=caption_text,
                font_path=font_path,
                out_path=caption_path,
                font_size=font_size,
                stroke_width=stroke_width,
                max_chars_per_line=max_chars,
                uppercase=uppercase,
            )

            # Stage 3: Apply LUT (skips gracefully if no LUT)
            final_path = str(output_dir / f"{clip_id}_final.mp4")
            apply_lut(
                clip_path=caption_path,
                lut_path=lut_path,
                out_path=final_path,
            )

            # Clean up intermediates
            if Path(cut_path).exists() and cut_path != final_path:
                os.remove(cut_path)
            if Path(caption_path).exists() and caption_path != final_path:
                os.remove(caption_path)

            produced_clip = dict(clip)
            produced_clip["output_path"] = final_path
            produced_clip["status"] = "produced"
            produced.append(produced_clip)

        except Exception as e:
            print(f"[VisualProducer] ERROR on {clip_id}: {e}")
            produced.append({
                **clip,
                "output_path": None,
                "status": "failed",
                "error": str(e),
            })

    successful = sum(1 for p in produced if p["status"] == "produced")
    print(f"\n[VisualProducer] Done: {successful}/{len(candidates)} clips produced successfully.")
    return produced


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import sys

    if len(sys.argv) < 4:
        print("Usage: python visual_producer.py <src_video> <candidates.json> <output_dir>")
        sys.exit(1)

    src = sys.argv[1]
    candidates_file = sys.argv[2]
    out_dir = sys.argv[3]

    with open(candidates_file) as f:
        data = json.load(f)
    clips = data.get("clips", data) if isinstance(data, dict) else data

    with open("../brand_constitution.json") as f:
        const = json.load(f)

    results = produce_clips(clips, src, const, out_dir)
    for r in results:
        print(f"  {r['status']}: {r.get('output_path', r.get('error', ''))}")
