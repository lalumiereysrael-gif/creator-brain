"""
Agent 6 — Voiceover Agent
Microsoft edge-tts: free, high-quality TTS (no API key needed).
Captions are generated via faster-whisper for accurate word timing.
"""

import asyncio
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List


VOICES = {
    "male_us":    "en-US-GuyNeural",
    "female_us":  "en-US-JennyNeural",
    "male_uk":    "en-GB-RyanNeural",
    "female_uk":  "en-GB-LibbyNeural",
    "male_au":    "en-AU-WilliamNeural",
    "female_au":  "en-AU-NatashaNeural",
}


@dataclass
class VoiceoverResult:
    audio_path: str
    srt_path: str
    duration: float
    segments: List[dict]  # [{start, end, text}, ...]


def _segments_to_srt(segments: List[dict], srt_path: str):
    """Write faster-whisper segments to SRT file."""

    def fmt(t: float) -> str:
        h = int(t // 3600)
        m = int((t % 3600) // 60)
        s = t % 60
        return f"{h:02d}:{m:02d}:{s:06.3f}".replace(".", ",")

    with open(srt_path, "w", encoding="utf-8") as f:
        for i, seg in enumerate(segments, 1):
            text = seg["text"].strip().upper()
            if not text:
                continue
            f.write(f"{i}\n{fmt(seg['start'])} --> {fmt(seg['end'])}\n{text}\n\n")


async def _generate_audio_edge_tts(text: str, audio_path: str, voice: str):
    """Generate audio via edge-tts (requires Microsoft TTS access)."""
    try:
        import edge_tts
    except ImportError:
        raise ImportError("edge-tts not installed. Run: pip install edge-tts")

    voice_name = VOICES.get(voice, VOICES["male_us"])
    communicate = edge_tts.Communicate(text, voice_name, rate="+5%")

    with open(audio_path, "wb") as f:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])


def _generate_audio_espeak(text: str, audio_path: str, voice: str):
    """
    Fallback: generate audio via espeak-ng (local, no network needed).
    Writes WAV then converts to MP3 via ffmpeg.
    """
    import subprocess
    import tempfile

    # Map voice keys to espeak-ng voices
    espeak_voices = {
        "male_us":   "en-us",
        "female_us": "en-us+f3",
        "male_uk":   "en-gb",
        "female_uk": "en-gb+f3",
        "male_au":   "en",
        "female_au": "en+f3",
    }
    espeak_voice = espeak_voices.get(voice, "en-us")

    wav_path = audio_path.replace(".mp3", ".wav")

    # Generate WAV with espeak-ng
    subprocess.run([
        "espeak-ng",
        "-v", espeak_voice,
        "-s", "145",    # speed (words/min)
        "-a", "180",    # amplitude
        "-p", "50",     # pitch
        "-w", wav_path,
        text,
    ], check=True, capture_output=True)

    # Convert WAV → MP3
    subprocess.run([
        "/usr/bin/ffmpeg", "-y",
        "-i", wav_path,
        "-codec:a", "libmp3lame", "-b:a", "128k",
        audio_path,
    ], check=True, capture_output=True)

    # Remove WAV
    try:
        Path(wav_path).unlink(missing_ok=True)
    except Exception:
        pass


async def _generate_audio_async(text: str, audio_path: str, voice: str):
    """Try edge-tts first; fall back to espeak-ng on network failure."""
    try:
        await _generate_audio_edge_tts(text, audio_path, voice)
    except Exception as e:
        print(f"[Voiceover] edge-tts failed ({type(e).__name__}: {e}) — falling back to espeak-ng")
        _generate_audio_espeak(text, audio_path, voice)


def _get_audio_duration(audio_path: str) -> float:
    """Get audio duration via ffprobe."""
    import json, subprocess
    result = subprocess.run(
        ["/usr/bin/ffprobe", "-v", "quiet", "-print_format", "json",
         "-show_format", audio_path],
        capture_output=True, text=True, timeout=10,
    )
    try:
        data = json.loads(result.stdout)
        return float(data.get("format", {}).get("duration", 0))
    except Exception:
        return 0.0


def _estimate_timing_from_text(text: str, duration: float) -> List[dict]:
    """
    Generate caption segments with estimated timing from text + duration.
    Splits into ~8-word chunks, distributes timing proportionally by word count.
    No model needed — works offline on any hardware.
    """
    words = text.split()
    total_words = len(words)
    if total_words == 0 or duration <= 0:
        return [{"start": 0.0, "end": duration, "text": text}]

    # Group into chunks of ~8 words
    chunk_size = 8
    chunks = []
    for i in range(0, len(words), chunk_size):
        chunks.append(" ".join(words[i:i + chunk_size]))

    # Assign timing proportionally
    secs_per_word = duration / total_words
    segments = []
    cursor = 0.0
    for chunk in chunks:
        chunk_words = len(chunk.split())
        chunk_dur = chunk_words * secs_per_word
        segments.append({
            "start": round(cursor, 3),
            "end":   round(cursor + chunk_dur, 3),
            "text":  chunk,
        })
        cursor += chunk_dur

    return segments


async def generate_voiceover_async(
    text: str,
    output_dir: str,
    voice: str = "male_us",
) -> VoiceoverResult:
    """
    Async version — use this when already inside an event loop.
    Generates audio via edge-tts (falls back to espeak-ng).
    Captions are estimated from text + duration — no Whisper needed.
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    audio_path = str(output_dir / "voiceover.mp3")
    srt_path   = str(output_dir / "captions.srt")

    print(f"[Voiceover] Generating audio ({VOICES.get(voice, voice)})...")
    await _generate_audio_async(text, audio_path, voice)

    if not Path(audio_path).exists() or Path(audio_path).stat().st_size < 100:
        raise RuntimeError(f"Voiceover audio generation failed: {audio_path}")

    duration = _get_audio_duration(audio_path)
    if duration <= 0:
        duration = len(text.split()) / 2.5  # rough fallback

    print(f"[Voiceover] Estimating caption timing ({duration:.1f}s)...")
    segments = _estimate_timing_from_text(text, duration)
    _segments_to_srt(segments, srt_path)

    print(f"[Voiceover] Done: {audio_path} ({duration:.1f}s, {len(segments)} caption blocks)")

    return VoiceoverResult(
        audio_path=audio_path,
        srt_path=srt_path,
        duration=duration,
        segments=segments,
    )


def generate_voiceover(
    text: str,
    output_dir: str,
    voice: str = "male_us",
) -> VoiceoverResult:
    """Synchronous wrapper — safe to call from non-async code."""
    return asyncio.run(generate_voiceover_async(text, output_dir, voice))


# ── CLI ───────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import sys

    text = " ".join(sys.argv[1:]) if len(sys.argv) > 1 else (
        "Here is the system. Most people waste 3 hours a day on tasks that "
        "can be automated in 15 minutes. The mechanism is simple. Build the "
        "infrastructure once. Let it run forever. That is the framework."
    )
    result = generate_voiceover(text, output_dir="/tmp/vo_test", voice="male_us")
    print(f"\nAudio  : {result.audio_path}")
    print(f"SRT    : {result.srt_path}")
    print(f"Length : {result.duration:.1f}s")
    print(f"Segs   : {len(result.segments)}")
