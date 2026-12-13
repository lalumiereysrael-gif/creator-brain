"""
Agent 1 — Archivist & Clip Hunter
Uses faster-whisper for transcription and ChromaDB for semantic scoring.
"""

import json
import os
import time
from pathlib import Path
from typing import Optional

# Patch av.open to accept metadata_errors kwarg (removed in PyAV 19.x)
import av as _av
_av_open_orig = _av.open
def _av_open_patched(*args, **kwargs):
    kwargs.pop("metadata_errors", None)
    return _av_open_orig(*args, **kwargs)
_av.open = _av_open_patched

from faster_whisper import WhisperModel
import chromadb


# ---------------------------------------------------------------------------
# Transcription
# ---------------------------------------------------------------------------

def transcribe_video(
    video_path: str,
    model_size: str = "base",
    device: str = "cpu",
    compute_type: str = "int8",
) -> list[dict]:
    """
    Transcribe a video/audio file using faster-whisper.

    Returns a list of segment dicts:
        {start: float, end: float, text: str}
    """
    model = WhisperModel(model_size, device=device, compute_type=compute_type)
    segments, info = model.transcribe(video_path, beam_size=5)

    print(f"[ClipHunter] Detected language: {info.language} "
          f"(probability {info.language_probability:.2f})")

    result = []
    for seg in segments:
        result.append({
            "start": round(seg.start, 2),
            "end": round(seg.end, 2),
            "text": seg.text.strip(),
        })

    print(f"[ClipHunter] Transcribed {len(result)} segments from {video_path}")
    return result


# ---------------------------------------------------------------------------
# Semantic Scoring
# ---------------------------------------------------------------------------

def score_segment(
    text: str,
    collection: chromadb.Collection,
    n_results: int = 3,
) -> float:
    """
    Query the ChromaDB collection for semantic similarity.

    Returns a score in [0, 1] where 1 = perfect match to corpus.
    ChromaDB cosine distance is in [0, 2]; we convert to similarity.
    """
    if not text.strip():
        return 0.0

    results = collection.query(
        query_texts=[text],
        n_results=min(n_results, collection.count() or 1),
        include=["distances"],
    )

    distances = results.get("distances", [[]])[0]
    if not distances:
        return 0.0

    # Cosine distance in ChromaDB ranges [0, 2]; 0 = identical, 2 = opposite
    # Convert to similarity: score = 1 - (mean_distance / 2)
    mean_dist = sum(distances) / len(distances)
    score = max(0.0, min(1.0, 1.0 - (mean_dist / 2.0)))
    return round(score, 4)


# ---------------------------------------------------------------------------
# Clip Merging Helpers
# ---------------------------------------------------------------------------

def _merge_segments_into_windows(
    segments: list[dict],
    min_sec: float,
    max_sec: float,
) -> list[dict]:
    """
    Merge consecutive transcription segments into windows that respect
    clip_min_seconds and clip_max_seconds from the brand constitution.
    """
    if not segments:
        return []

    windows = []
    buf_start = segments[0]["start"]
    buf_end = segments[0]["end"]
    buf_text = segments[0]["text"]

    for seg in segments[1:]:
        prospective_duration = seg["end"] - buf_start

        if prospective_duration <= max_sec:
            # Keep growing the buffer
            buf_end = seg["end"]
            buf_text += " " + seg["text"]
        else:
            # Flush current buffer if it meets minimum duration
            if buf_end - buf_start >= min_sec:
                windows.append({
                    "start": buf_start,
                    "end": buf_end,
                    "text": buf_text.strip(),
                })
            # Start new buffer
            buf_start = seg["start"]
            buf_end = seg["end"]
            buf_text = seg["text"]

    # Flush final buffer
    if buf_end - buf_start >= min_sec:
        windows.append({
            "start": buf_start,
            "end": buf_end,
            "text": buf_text.strip(),
        })

    return windows


# ---------------------------------------------------------------------------
# Main Entry Point
# ---------------------------------------------------------------------------

def hunt_clips(
    video_path: str,
    collection: chromadb.Collection,
    constitution: dict,
    drive_path: Optional[str] = None,
    model_size: str = "base",
    device: str = "cpu",
) -> list[dict]:
    """
    Full clip hunting pipeline:
      1. Transcribe the video
      2. Merge segments into candidate windows
      3. Score each window against the brand corpus
      4. Filter by brand_score_threshold
      5. Optionally save results to drive_path as JSON

    Returns list of {start, end, text, score} dicts, sorted by score descending.
    """
    min_sec = constitution.get("clip_min_seconds", 18)
    max_sec = constitution.get("clip_max_seconds", 55)
    threshold = constitution.get("brand_score_threshold", 0.72)

    # Step 1: Transcribe
    segments = transcribe_video(video_path, model_size=model_size, device=device)

    if not segments:
        print("[ClipHunter] No segments found — aborting.")
        return []

    # Step 2: Merge into candidate windows
    windows = _merge_segments_into_windows(segments, min_sec, max_sec)
    print(f"[ClipHunter] Built {len(windows)} candidate windows "
          f"({min_sec}–{max_sec}s each)")

    # Step 3 + 4: Score and filter
    candidates = []
    for win in windows:
        score = score_segment(win["text"], collection)
        if score >= threshold:
            candidates.append({
                "start": win["start"],
                "end": win["end"],
                "text": win["text"],
                "score": score,
                "duration": round(win["end"] - win["start"], 2),
            })

    candidates.sort(key=lambda x: x["score"], reverse=True)

    print(f"[ClipHunter] {len(candidates)} clips passed threshold {threshold} "
          f"(out of {len(windows)} windows)")

    # Step 5: Persist results
    if drive_path:
        out_file = Path(drive_path) / "clip_candidates.json"
        out_file.parent.mkdir(parents=True, exist_ok=True)
        with open(out_file, "w") as f:
            json.dump(
                {
                    "source_video": str(video_path),
                    "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "total_windows": len(windows),
                    "passed_threshold": len(candidates),
                    "threshold_used": threshold,
                    "clips": candidates,
                },
                f,
                indent=2,
            )
        print(f"[ClipHunter] Results saved to {out_file}")

    return candidates


# ---------------------------------------------------------------------------
# CLI usage
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import sys
    from brain import CreatorBrain

    if len(sys.argv) < 3:
        print("Usage: python clip_hunter.py <video_path> <corpus_dir> [output_json_dir]")
        sys.exit(1)

    video = sys.argv[1]
    corpus = sys.argv[2]
    out = sys.argv[3] if len(sys.argv) > 3 else "."

    brain = CreatorBrain(db_path="chroma_db")
    brain.ingest_corpus(corpus)

    with open("../brand_constitution.json") as f:
        const = json.load(f)

    clips = hunt_clips(video, brain.collection, const, drive_path=out)
    for c in clips:
        print(f"  [{c['start']}s → {c['end']}s] score={c['score']} | {c['text'][:80]}")
