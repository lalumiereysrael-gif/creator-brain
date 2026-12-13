"""
Agent 8 — Video Assembler
Assembles faceless video: B-roll + voiceover + captions + optional music.
Outputs vertical (9:16) for TikTok/Reels/Shorts or horizontal (16:9) for YouTube.
"""

import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import List, Optional


_FFMPEG_BIN  = "/usr/bin/ffmpeg"
_FFPROBE_BIN = "/usr/bin/ffprobe"

RESOLUTIONS = {
    "vertical":   (1080, 1920),   # 9:16 — TikTok, Reels, Shorts
    "horizontal": (1920, 1080),   # 16:9 — YouTube long-form
    "square":     (1080, 1080),   # 1:1  — Instagram feed
}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _get_duration(path: str) -> float:
    """Return duration in seconds via ffprobe."""
    result = subprocess.run(
        [
            _FFPROBE_BIN, "-v", "quiet",
            "-print_format", "json",
            "-show_format",
            path,
        ],
        capture_output=True, text=True, timeout=15,
    )
    try:
        data = json.loads(result.stdout)
        return float(data.get("format", {}).get("duration", 0))
    except (json.JSONDecodeError, ValueError):
        return 0.0


def _run(cmd: List[str], label: str = ""):
    """Run an FFmpeg command, raise on failure with stderr output."""
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(
            f"[VideoAssembler] FFmpeg failed ({label}):\n{result.stderr[-2000:]}"
        )


def _hex_to_ass_color(hex_color: str, alpha: int = 0) -> str:
    """
    Convert HTML hex color to libass AABBGGRR format.
    alpha: 0 = fully opaque, 255 = fully transparent.
    """
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    r = int(h[0:2], 16)
    g = int(h[2:4], 16)
    b = int(h[4:6], 16)
    return f"&H{alpha:02X}{b:02X}{g:02X}{r:02X}"


# ── Main assembler ────────────────────────────────────────────────────────────

def assemble_video(
    voiceover_path: str,
    srt_path: str,
    broll_clips: List[str],
    output_dir: str,
    music_path: Optional[str] = None,
    orientation: str = "vertical",
    music_volume: float = 0.08,
    constitution: Optional[dict] = None,
) -> dict:
    """
    Assemble a faceless video from components.

    Pipeline:
      1. Loop B-roll clips to cover voiceover duration
      2. Scale/crop to target resolution
      3. Merge voiceover audio (+ optional background music)
      4. Burn synchronized SRT captions
      5. Output final MP4

    Args:
        voiceover_path: Path to voiceover MP3.
        srt_path: Path to SRT subtitle file.
        broll_clips: List of local B-roll MP4 paths.
        output_dir: Where to write the final video.
        music_path: Optional background music MP3 path.
        orientation: "vertical" | "horizontal" | "square".
        music_volume: Background music volume (0.0–1.0).
        constitution: brand_constitution dict for caption styling.

    Returns:
        dict with keys: path, orientation, duration.
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    target_w, target_h = RESOLUTIONS.get(orientation, RESOLUTIONS["vertical"])

    # ── Caption style from brand constitution ─────────────────────────────────
    if constitution:
        palette        = constitution.get("color_palette", {})
        text_color     = palette.get("text_light", "#F0F0F0")
        stroke_color   = palette.get("primary", "#0A0A0A")
        font_size      = constitution.get("caption_style", {}).get("font_size", 48)
    else:
        text_color   = "#F0F0F0"
        stroke_color = "#0A0A0A"
        font_size    = 48

    # libass font size is about half of pixel size
    ass_font_size  = max(16, font_size // 2)
    ass_primary    = _hex_to_ass_color(text_color)
    ass_outline    = _hex_to_ass_color(stroke_color)

    # ── 1. Get voiceover duration ─────────────────────────────────────────────
    vo_duration = _get_duration(voiceover_path)
    if vo_duration <= 0:
        raise ValueError(f"Could not read voiceover duration: {voiceover_path}")
    print(f"[VideoAssembler] Voiceover: {vo_duration:.1f}s | B-roll clips: {len(broll_clips)}")

    # ── 2. Build concat list (loop B-roll until duration is covered) ──────────
    concat_list = output_dir / "_concat_list.txt"

    # Pre-compute clip durations once
    clip_durations = [(clip, _get_duration(clip)) for clip in broll_clips]
    # Remove zero-duration clips
    clip_durations = [(c, d) for c, d in clip_durations if d > 0]
    if not clip_durations:
        raise ValueError("All B-roll clips reported 0 duration")

    target_footage = vo_duration + 10  # +10s buffer
    total_accumulated = 0.0
    with open(concat_list, "w") as f:
        while total_accumulated < target_footage:
            for clip, dur in clip_durations:
                abs_path = str(Path(clip).resolve())
                f.write(f"file '{abs_path}'\n")
                total_accumulated += dur
                if total_accumulated >= target_footage:
                    break

    # ── 3. Concat + scale B-roll (strip audio) ────────────────────────────────
    broll_scaled = output_dir / "_broll_scaled.mp4"

    # Scale to cover target resolution, then center-crop
    scale_filter = (
        f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
        f"crop={target_w}:{target_h}"
    )

    _run([
        _FFMPEG_BIN, "-y",
        "-f", "concat", "-safe", "0", "-i", str(concat_list),
        "-vf", scale_filter,
        "-t", str(vo_duration),
        "-an",
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        str(broll_scaled),
    ], "concat+scale")
    print(f"[VideoAssembler] B-roll scaled: {broll_scaled}")

    # ── 4. Merge audio (voiceover [+ music]) ─────────────────────────────────
    merged_audio = output_dir / "_audio_merged.aac"

    if music_path and Path(music_path).exists():
        _run([
            _FFMPEG_BIN, "-y",
            "-i", voiceover_path,
            "-i", music_path,
            "-filter_complex",
            f"[0:a]volume=1.0[vo];[1:a]volume={music_volume},aloop=loop=-1:size=2e+09[music];"
            f"[vo][music]amix=inputs=2:duration=first[out]",
            "-map", "[out]",
            "-t", str(vo_duration),
            "-c:a", "aac", "-b:a", "192k",
            str(merged_audio),
        ], "audio-mix")
        print(f"[VideoAssembler] Audio mixed (VO + music @ {int(music_volume*100)}%)")
    else:
        _run([
            _FFMPEG_BIN, "-y",
            "-i", voiceover_path,
            "-t", str(vo_duration),
            "-c:a", "aac", "-b:a", "192k",
            str(merged_audio),
        ], "audio-copy")

    # ── 5. Burn captions ─────────────────────────────────────────────────────
    out_path = output_dir / f"faceless_{orientation}.mp4"

    # Escape SRT path for FFmpeg subtitles filter
    srt_abs = str(Path(srt_path).resolve())
    srt_escaped = srt_abs.replace("\\", "/").replace(":", "\\:")

    # Build force_style string for libass
    force_style = (
        f"FontName=DejaVu Sans,"
        f"FontSize={ass_font_size},"
        f"PrimaryColour={ass_primary},"
        f"OutlineColour={ass_outline},"
        f"Outline=2,"
        f"Bold=1,"
        f"Alignment=2,"        # bottom-center
        f"MarginV=50"
    )

    subtitle_filter = f"subtitles='{srt_escaped}':force_style='{force_style}'"

    _run([
        _FFMPEG_BIN, "-y",
        "-i", str(broll_scaled),
        "-i", str(merged_audio),
        "-filter_complex", f"[0:v]{subtitle_filter}[v]",
        "-map", "[v]",
        "-map", "1:a",
        "-c:v", "libx264", "-preset", "fast", "-crf", "22",
        "-c:a", "aac", "-b:a", "192k",
        "-t", str(vo_duration),
        "-movflags", "+faststart",
        str(out_path),
    ], "caption-burn")

    print(f"[VideoAssembler] Final: {out_path}")

    # ── Cleanup intermediates ─────────────────────────────────────────────────
    for tmp in [concat_list, broll_scaled, merged_audio]:
        try:
            Path(tmp).unlink(missing_ok=True)
        except Exception:
            pass

    return {
        "path": str(out_path),
        "orientation": orientation,
        "duration": vo_duration,
        "resolution": f"{target_w}x{target_h}",
    }


# ── CLI ───────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import sys

    if len(sys.argv) < 4:
        print("Usage: python video_assembler.py <voiceover.mp3> <captions.srt> <broll_dir> [output_dir]")
        sys.exit(1)

    vo     = sys.argv[1]
    srt    = sys.argv[2]
    broll  = list(Path(sys.argv[3]).glob("*.mp4"))
    outdir = sys.argv[4] if len(sys.argv) > 4 else "/tmp/assembler_test"

    result = assemble_video(
        voiceover_path=vo,
        srt_path=srt,
        broll_clips=[str(b) for b in broll],
        output_dir=outdir,
    )
    print(result)
