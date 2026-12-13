"""
Master Orchestrator — Creator Growth Intelligence System
Calls all 4 agents in sequence, handles per-clip errors gracefully,
prints a summary table on completion.
"""

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import Optional

# ---------------------------------------------------------------------------
# Internal imports
# ---------------------------------------------------------------------------
# Allow running from project root or agents/ subdirectory
sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent / "agents"))

from brain import CreatorBrain
from agents.clip_hunter import hunt_clips
from agents.visual_producer import produce_clips
from agents.telegram_gate import TelegramGate, BrandRulesChecker
from agents.heatmap_engine import analyze_thumbnail


# ---------------------------------------------------------------------------
# Summary Table Printer
# ---------------------------------------------------------------------------

def _print_summary(results: list[dict], elapsed: float):
    """
    Print a formatted summary table of all processed clips.
    """
    col_w = [5, 10, 8, 10, 10, 12, 10, 36]
    headers = ["#", "Start→End", "Score", "BrandChk", "Approval", "Hotspot", "Status", "Output"]

    sep = "+" + "+".join("-" * w for w in col_w) + "+"
    header_row = "|" + "|".join(
        h.center(w) for h, w in zip(headers, col_w)
    ) + "|"

    print("\n" + "=" * 100)
    print(" CREATOR BRAIN — PIPELINE SUMMARY ".center(100, "="))
    print("=" * 100)
    print(sep)
    print(header_row)
    print(sep)

    ok = 0
    skipped = 0
    failed = 0

    for i, r in enumerate(results):
        start = r.get("start", 0)
        end = r.get("end", 0)
        score = r.get("score", 0)
        brand_score = r.get("brand_check_score", "-")
        approval = r.get("approval", "-")
        hotspot = r.get("hotspot_quadrant", "-")
        status = r.get("pipeline_status", "unknown")
        out = r.get("output_path") or r.get("error", "")

        # Truncate output path
        out_display = str(out)[-34:] if len(str(out)) > 34 else str(out)

        row = "|" + "|".join([
            str(i + 1).center(col_w[0]),
            f"{start:.1f}→{end:.1f}s".center(col_w[1]),
            f"{score:.3f}".center(col_w[2]),
            (f"{brand_score:.2f}" if isinstance(brand_score, float) else str(brand_score)).center(col_w[3]),
            str(approval).center(col_w[4]),
            str(hotspot).center(col_w[5]),
            status.center(col_w[6]),
            out_display.ljust(col_w[7]),
        ]) + "|"

        print(row)

        if status == "produced":
            ok += 1
        elif status in ("rejected", "timeout", "skipped"):
            skipped += 1
        else:
            failed += 1

    print(sep)
    print(
        f"\n  Total clips passed semantic gate : {len(results)}\n"
        f"  Produced (approved + rendered)   : {ok}\n"
        f"  Skipped (rejected/timeout)       : {skipped}\n"
        f"  Failed (render/processing error) : {failed}\n"
        f"  Pipeline elapsed time            : {elapsed:.1f}s\n"
    )
    print("=" * 100 + "\n")


# ---------------------------------------------------------------------------
# Main Pipeline
# ---------------------------------------------------------------------------

async def run_pipeline(
    raw_video_path: str,
    corpus_dir: str,
    output_dir: str,
    constitution_path: str,
    drive_base: str,
    font_path: Optional[str] = None,
    lut_path: Optional[str] = None,
    chroma_db_path: Optional[str] = None,
    skip_telegram: bool = False,
    whisper_model: str = "base",
    whisper_device: str = "cpu",
) -> list[dict]:
    """
    Full pipeline: Clip Hunt → Visual Produce → Telegram Approval → Heatmap

    Args:
        raw_video_path: Path to the source video.
        corpus_dir: Directory of .txt corpus files for the brain.
        output_dir: Where produced clips are saved.
        constitution_path: Path to brand_constitution.json.
        drive_base: Base path for Drive-style folder structure.
        font_path: Optional path to .ttf font for caption rendering.
        lut_path: Optional path to .cube LUT file.
        chroma_db_path: Override for ChromaDB storage path.
        skip_telegram: If True, auto-approve all clips (CI/test mode).
        whisper_model: faster-whisper model size (tiny/base/small/medium/large).
        whisper_device: "cpu" or "cuda".

    Returns:
        List of result dicts with pipeline status per clip.
    """
    t_start = time.time()

    # --- Validate inputs ---
    if not Path(raw_video_path).exists():
        raise FileNotFoundError(f"Source video not found: {raw_video_path}")
    if not Path(constitution_path).exists():
        raise FileNotFoundError(f"Brand constitution not found: {constitution_path}")

    with open(constitution_path) as f:
        constitution = json.load(f)

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    # --- Step 0: Initialize brain ---
    db_path = chroma_db_path or str(Path(drive_base) / "chroma_db")
    print("\n[Orchestrator] Step 0: Initializing CreatorBrain...")
    brain = CreatorBrain(db_path=db_path)

    if brain.count() == 0:
        print(f"[Orchestrator] Brain is empty — ingesting corpus from {corpus_dir}...")
        n = brain.ingest_corpus(corpus_dir)
        if n == 0:
            print("[Orchestrator] WARNING: Corpus is empty. Semantic scoring will be low.")
    else:
        print(f"[Orchestrator] Brain has {brain.count()} documents. Skipping re-ingestion.")

    # --- Step 1: Clip hunting ---
    print("\n[Orchestrator] Step 1: Hunting clips...")
    candidates = hunt_clips(
        video_path=raw_video_path,
        collection=brain.collection,
        constitution=constitution,
        drive_path=str(Path(drive_base) / "output"),
        model_size=whisper_model,
        device=whisper_device,
    )

    if not candidates:
        print("[Orchestrator] No clips passed the semantic gate. Pipeline complete.")
        _print_summary([], time.time() - t_start)
        return []

    print(f"[Orchestrator] {len(candidates)} candidate clips found.")

    # --- Step 2: Brand check + Telegram approval ---
    checker = BrandRulesChecker()
    gate = None

    if not skip_telegram:
        try:
            gate = TelegramGate()
            await gate.start()
        except EnvironmentError as e:
            print(f"[Orchestrator] Telegram unavailable ({e}) — running in auto-approve mode.")
            gate = None

    approved_candidates = []
    approval_results = []

    for clip in candidates:
        brand_score, violations = checker.check(clip["text"], constitution)
        clip["brand_check_score"] = brand_score
        clip["brand_violations"] = violations

        if skip_telegram or gate is None:
            clip["approval"] = "approved"
            approved_candidates.append(clip)
            approval_results.append(clip)
            continue

        try:
            # Create a stub path if clip hasn't been produced yet
            stub_path = str(output_dir / f"preview_{clip['start']:.0f}s.mp4")
            decision = await gate.send_for_approval(
                clip_path=stub_path,
                caption=clip["text"][:200],
                score=brand_score,
                violations=violations,
                timeout_seconds=300,
            )
            clip["approval"] = decision

            if decision == "approved":
                approved_candidates.append(clip)

        except Exception as e:
            print(f"[Orchestrator] Telegram error on clip {clip['start']}s: {e}")
            clip["approval"] = "error"
            clip["approval_error"] = str(e)

        approval_results.append(clip)

    if gate:
        await gate.stop()

    print(f"[Orchestrator] {len(approved_candidates)}/{len(candidates)} clips approved.")

    # --- Step 3: Visual production ---
    print("\n[Orchestrator] Step 3: Producing clips...")
    produced = produce_clips(
        candidates=approved_candidates,
        src_video=raw_video_path,
        constitution=constitution,
        output_dir=str(output_dir),
        font_path=font_path,
        lut_path=lut_path,
    )

    # Merge production results back into approval_results
    produced_map = {
        (p["start"], p["end"]): p
        for p in produced
    }
    for clip in approval_results:
        key = (clip["start"], clip["end"])
        if key in produced_map:
            p = produced_map[key]
            clip["output_path"] = p.get("output_path")
            clip["pipeline_status"] = p.get("status", "unknown")
            if "error" in p:
                clip["production_error"] = p["error"]
        elif clip.get("approval") not in ("approved",):
            clip["pipeline_status"] = "skipped"
        else:
            clip["pipeline_status"] = "unknown"

    # --- Step 4: Heatmap analysis ---
    print("\n[Orchestrator] Step 4: Generating attention heatmaps...")
    heatmap_dir = output_dir / "heatmaps"

    for clip in approval_results:
        if clip.get("pipeline_status") != "produced":
            clip["hotspot_quadrant"] = "-"
            continue

        out_path = clip.get("output_path")
        if not out_path or not Path(out_path).exists():
            clip["hotspot_quadrant"] = "-"
            continue

        try:
            metrics = analyze_thumbnail(
                clip_path=out_path,
                output_dir=str(heatmap_dir),
                timestamp=1.0,
            )
            clip["hotspot_quadrant"] = metrics.get("hotspot_quadrant", "-")
            clip["heatmap_path"] = metrics.get("heatmap", "-")
            clip["peak_saliency"] = metrics.get("peak_saliency", 0)
            clip["attention_spread"] = metrics.get("attention_spread", 0)
        except Exception as e:
            print(f"[Orchestrator] Heatmap error for {out_path}: {e}")
            clip["hotspot_quadrant"] = "error"

    # --- Save final manifest ---
    manifest_path = output_dir / "pipeline_manifest.json"
    with open(manifest_path, "w") as f:
        json.dump(
            {
                "source_video": raw_video_path,
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "total_clips": len(approval_results),
                "produced": sum(1 for c in approval_results if c.get("pipeline_status") == "produced"),
                "clips": approval_results,
            },
            f,
            indent=2,
            default=str,
        )
    print(f"[Orchestrator] Manifest saved → {manifest_path}")

    # --- Summary ---
    elapsed = time.time() - t_start
    _print_summary(approval_results, elapsed)

    return approval_results


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="Creator Brain — Full Pipeline Orchestrator"
    )
    parser.add_argument("video", help="Path to raw source video")
    parser.add_argument("--corpus", default="corpus", help="Path to corpus directory")
    parser.add_argument("--output", default="output", help="Output directory for clips")
    parser.add_argument(
        "--constitution",
        default=str(Path(__file__).parent / "brand_constitution.json"),
        help="Path to brand_constitution.json",
    )
    parser.add_argument(
        "--drive-base",
        default=str(Path(__file__).parent),
        help="Drive base directory",
    )
    parser.add_argument("--font", default=None, help="Path to .ttf font file")
    parser.add_argument("--lut", default=None, help="Path to .cube LUT file")
    parser.add_argument("--chroma-db", default=None, help="ChromaDB storage path")
    parser.add_argument(
        "--skip-telegram",
        action="store_true",
        help="Auto-approve all clips (no Telegram gate)",
    )
    parser.add_argument(
        "--whisper-model",
        default="base",
        choices=["tiny", "base", "small", "medium", "large-v2", "large-v3"],
        help="faster-whisper model size",
    )
    parser.add_argument(
        "--device",
        default="cpu",
        choices=["cpu", "cuda"],
        help="Transcription device",
    )

    args = parser.parse_args()

    asyncio.run(
        run_pipeline(
            raw_video_path=args.video,
            corpus_dir=args.corpus,
            output_dir=args.output,
            constitution_path=args.constitution,
            drive_base=args.drive_base,
            font_path=args.font,
            lut_path=args.lut,
            chroma_db_path=args.chroma_db,
            skip_telegram=args.skip_telegram,
            whisper_model=args.whisper_model,
            whisper_device=args.device,
        )
    )


if __name__ == "__main__":
    main()
