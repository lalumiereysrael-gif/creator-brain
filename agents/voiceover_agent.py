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


async def _generate_audio_async(text: str, audio_path: str, voice: str):
    """Generate audio file via edge-tts."""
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


def _transcribe_for_timing(audio_path: str) -> List[dict]:
    """
    Transcribe audio with faster-whisper (tiny model) to get sentence-level timing.
    Returns list of {start, end, text} dicts.
    """
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise ImportError("faster-whisper not installed.")

    model = WhisperModel("tiny", device="cpu", compute_type="int8")
    segments_iter, _ = model.transcribe(audio_path, language="en")

    result = []
    last_end = 0.0
    for seg in segments_iter:
        result.append({
            "start": seg.start,
            "end": seg.end,
            "text": seg.text.strip(),
        })
        last_end = seg.end

    return result, last_end


def generate_voiceover(
    text: str,
    output_dir: str,
    voice: str = "male_us",
) -> VoiceoverResult:
    """
    Generate voiceover MP3 + timed SRT captions.

    Uses edge-tts for audio, faster-whisper for caption timing.

    Args:
        text: Full script text to speak.
        output_dir: Directory to write voiceover.mp3 + captions.srt.
        voice: Voice key (see VOICES dict).

    Returns:
        VoiceoverResult with paths and timing data.
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    audio_path = str(output_dir / "voiceover.mp3")
    srt_path = str(output_dir / "captions.srt")

    # Step 1: Generate audio
    print(f"[Voiceover] Generating audio ({VOICES.get(voice, voice)})...")
    asyncio.run(_generate_audio_async(text, audio_path, voice))

    if not Path(audio_path).exists() or Path(audio_path).stat().st_size < 100:
        raise RuntimeError(f"Voiceover audio generation failed: {audio_path}")

    # Step 2: Transcribe for timing
    print("[Voiceover] Transcribing for caption timing...")
    segments, duration = _transcribe_for_timing(audio_path)

    # Step 3: Write SRT
    _segments_to_srt(segments, srt_path)

    print(
        f"[Voiceover] Done: {audio_path} "
        f"({duration:.1f}s, {len(segments)} caption blocks)"
    )

    return VoiceoverResult(
        audio_path=audio_path,
        srt_path=srt_path,
        duration=duration,
        segments=segments,
    )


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
