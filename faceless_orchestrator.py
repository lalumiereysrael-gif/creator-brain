"""
Faceless Pipeline Orchestrator
Topic → Script → Voiceover → B-roll → Video → Thumbnail → Approval → Upload

Usage:
  python faceless_orchestrator.py "how AI is replacing manual workflows" \\
      --niche technology \\
      --platforms youtube tiktok \\
      --duration 60 \\
      --voice male_us \\
      --skip-telegram
"""

import asyncio
import json
import os
import random
import sys
import time
from pathlib import Path
from typing import List, Optional

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent / "agents"))

from agents.script_generator   import generate_script
from agents.voiceover_agent    import generate_voiceover_async as generate_voiceover
from agents.broll_fetcher      import fetch_broll
from agents.video_assembler    import assemble_video
from agents.thumbnail_generator import generate_thumbnail
from agents.telegram_gate      import TelegramGate, BrandRulesChecker
from agents.uploader           import (
    upload_youtube, upload_tiktok, upload_instagram, upload_facebook
)


VALID_PLATFORMS = {"youtube", "tiktok", "instagram", "facebook"}


async def run_faceless_pipeline(
    topic: str,
    niche: str               = "technology",
    platforms: List[str]     = None,
    output_dir: str          = "output/faceless",
    voice: str               = "male_us",
    duration_seconds: int    = 60,
    orientation: str         = "vertical",
    llm_model: str           = "openai/gpt-4o-mini",
    skip_telegram: bool      = True,
    constitution_path: str   = None,
    music_dir: str           = "music",
) -> dict:
    """
    Full faceless video pipeline.

    Steps:
      1  Script     — LLM via OpenRouter
      2  Voiceover  — edge-tts (free, no API key)
      3  B-roll     — Pexels API stock footage
      4  Video      — FFmpeg assembly (B-roll + VO + captions + music)
      5  Thumbnail  — Pillow + Pexels background (YouTube only)
      6  Approval   — Telegram gate (optional)
      7  Upload     — YouTube API / TikTok + IG + FB via Playwright

    Returns:
        manifest dict saved to output_dir/faceless_manifest.json
    """
    t_start = time.time()

    platforms = [p for p in (platforms or ["youtube"]) if p in VALID_PLATFORMS]
    if not platforms:
        platforms = ["youtube"]

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    # Load brand constitution
    if constitution_path is None:
        constitution_path = str(Path(__file__).parent / "brand_constitution.json")
    constitution = {}
    if Path(constitution_path).exists():
        with open(constitution_path) as f:
            constitution = json.load(f)

    manifest: dict = {
        "topic":     topic,
        "niche":     niche,
        "platforms": platforms,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "steps":     {},
    }

    _banner(f"FACELESS PIPELINE — {topic.upper()}")

    # ── 1. Script ─────────────────────────────────────────────────────────────
    _step(1, "Generating script...")
    platform_hint = "youtube_shorts" if "youtube" in platforms else "tiktok"
    script = generate_script(
        topic            = topic,
        niche            = niche,
        duration_seconds = duration_seconds,
        platform         = platform_hint,
        model            = llm_model,
    )
    manifest["steps"]["script"] = {
        "title":             script.title,
        "keywords":          script.keywords,
        "duration_estimate": script.duration_estimate,
        "word_count":        len(script.full_text.split()),
    }

    # Save script to disk
    script_path = output_dir / "script.json"
    with open(script_path, "w") as f:
        json.dump({
            "title":     script.title,
            "hook":      script.hook,
            "body":      script.body,
            "cta":       script.cta,
            "keywords":  script.keywords,
            "hashtags":  script.hashtags,
            "full_text": script.full_text,
        }, f, indent=2)

    # ── 2. Voiceover ──────────────────────────────────────────────────────────
    _step(2, f"Generating voiceover ({voice})...")
    voiceover = await generate_voiceover(
        text       = script.full_text,
        output_dir = str(output_dir),
        voice      = voice,
    )
    manifest["steps"]["voiceover"] = {
        "audio_path": voiceover.audio_path,
        "duration":   voiceover.duration,
        "captions":   len(voiceover.segments),
    }

    # ── 3. B-roll ─────────────────────────────────────────────────────────────
    _step(3, f"Fetching B-roll ({orientation})...")
    broll_orientation = "portrait" if orientation == "vertical" else "landscape"
    broll_clips = fetch_broll(
        keywords     = script.keywords,
        total_duration = voiceover.duration,
        output_dir   = str(output_dir / "broll"),
        orientation  = broll_orientation,
        max_clips    = 6,
    )

    if not broll_clips:
        # Fallback: use topic as keyword
        print(f"[Faceless] No clips found with keywords — retrying with topic '{topic}'")
        broll_clips = fetch_broll(
            keywords     = [topic],
            total_duration = voiceover.duration,
            output_dir   = str(output_dir / "broll"),
            orientation  = broll_orientation,
            max_clips    = 4,
        )

    if not broll_clips:
        raise RuntimeError("Could not fetch any B-roll clips from Pexels. Check PEXELS_API_KEY.")

    manifest["steps"]["broll"] = {"clips": len(broll_clips)}

    # ── 4. Assemble video ─────────────────────────────────────────────────────
    _step(4, f"Assembling video...")

    music_path = None
    music_dir_path = Path(music_dir)
    if music_dir_path.exists():
        music_files = (
            list(music_dir_path.glob("*.mp3")) +
            list(music_dir_path.glob("*.m4a")) +
            list(music_dir_path.glob("*.wav"))
        )
        if music_files:
            music_path = str(random.choice(music_files))
            print(f"[Faceless] Music: {Path(music_path).name}")

    video_result = assemble_video(
        voiceover_path = voiceover.audio_path,
        srt_path       = voiceover.srt_path,
        broll_clips    = broll_clips,
        output_dir     = str(output_dir),
        music_path     = music_path,
        orientation    = orientation,
        constitution   = constitution,
    )
    manifest["steps"]["video"] = video_result
    video_path = video_result["path"]

    # ── 5. Thumbnail ──────────────────────────────────────────────────────────
    _step(5, "Generating thumbnail...")
    thumbnail_path = str(output_dir / "thumbnail.jpg")
    generate_thumbnail(
        title        = script.title,
        keywords     = script.keywords,
        output_path  = thumbnail_path,
        constitution = constitution,
    )
    manifest["steps"]["thumbnail"] = {"path": thumbnail_path}

    # ── 6. Telegram approval ──────────────────────────────────────────────────
    approved = True
    if not skip_telegram:
        _step(6, "Telegram approval gate...")
        checker = BrandRulesChecker()
        brand_score, violations = checker.check(script.full_text, constitution)

        try:
            gate = TelegramGate()
            await gate.start()
            decision = await gate.send_for_approval(
                clip_path         = video_path,
                caption           = script.hook,
                score             = brand_score,
                violations        = violations,
                timeout_seconds   = 300,
            )
            await gate.stop()
            approved = (decision == "approved")
            manifest["steps"]["approval"] = {
                "decision":    decision,
                "brand_score": brand_score,
            }
        except Exception as e:
            print(f"[Faceless] Telegram error: {e} — auto-approving")
            manifest["steps"]["approval"] = {"decision": "auto-approved", "error": str(e)}
    else:
        manifest["steps"]["approval"] = {"decision": "auto-approved"}

    # ── 7. Upload ─────────────────────────────────────────────────────────────
    if not approved:
        print("[Faceless] Rejected — skipping upload.")
        manifest["steps"]["upload"] = {"status": "rejected"}
    else:
        _step(7, f"Uploading to {platforms}...")

        description   = script.hook + "\n\n" + "\n".join(script.body) + "\n\n" + script.cta
        caption_short = f"{script.hook} {script.cta} {' '.join(script.hashtags)}"

        upload_results: dict = {}

        for platform in platforms:
            print(f"[Faceless] → {platform}...")
            try:
                if platform == "youtube":
                    url = upload_youtube(
                        video_path       = video_path,
                        title            = script.title,
                        description      = description,
                        tags             = script.keywords + [h.lstrip("#") for h in script.hashtags],
                        thumbnail_path   = thumbnail_path,
                    )
                    upload_results["youtube"] = {
                        "status": "ok" if url else "no_credentials",
                        "url":    url,
                    }

                elif platform == "tiktok":
                    ok = upload_tiktok(video_path=video_path, caption=caption_short)
                    upload_results["tiktok"] = {"status": "ok" if ok else "failed"}

                elif platform == "instagram":
                    ok = upload_instagram(video_path=video_path, caption=caption_short)
                    upload_results["instagram"] = {"status": "ok" if ok else "failed"}

                elif platform == "facebook":
                    ok = upload_facebook(video_path=video_path, caption=caption_short)
                    upload_results["facebook"] = {"status": "ok" if ok else "failed"}

            except Exception as e:
                print(f"[Faceless] Upload error ({platform}): {e}")
                upload_results[platform] = {"status": "error", "error": str(e)}

        manifest["steps"]["upload"] = upload_results

    # ── Summary ───────────────────────────────────────────────────────────────
    elapsed = time.time() - t_start
    manifest["elapsed_seconds"] = round(elapsed, 1)

    manifest_path = output_dir / "faceless_manifest.json"
    with open(manifest_path, "w") as f:
        json.dump(manifest, f, indent=2, default=str)

    _banner(f"DONE — {elapsed:.1f}s")
    print(f"  Topic    : {topic}")
    print(f"  Title    : {script.title}")
    print(f"  Duration : {video_result['duration']:.1f}s")
    print(f"  Video    : {video_path}")
    print(f"  Thumbnail: {thumbnail_path}")
    print(f"  Platforms: {', '.join(platforms)}")
    print(f"  Manifest : {manifest_path}")
    print("=" * 60 + "\n")

    return manifest


# ── Helpers ───────────────────────────────────────────────────────────────────

def _banner(msg: str):
    print(f"\n{'=' * 60}\n  {msg}\n{'=' * 60}")


def _step(n: int, msg: str):
    print(f"\n[Faceless] Step {n}: {msg}")


# ── CLI ───────────────────────────────────────────────────────────────────────

def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="Creator Brain — Faceless Video Pipeline"
    )
    parser.add_argument("topic",          help="Video topic")
    parser.add_argument("--niche",        default="technology")
    parser.add_argument(
        "--platforms", nargs="+", default=["youtube"],
        choices=["youtube", "tiktok", "instagram", "facebook"],
    )
    parser.add_argument("--output",       default="output/faceless")
    parser.add_argument(
        "--voice", default="male_us",
        choices=["male_us", "female_us", "male_uk", "female_uk", "male_au", "female_au"],
    )
    parser.add_argument("--duration",     type=int,  default=60)
    parser.add_argument(
        "--orientation", default="vertical",
        choices=["vertical", "horizontal"],
    )
    parser.add_argument("--model",        default="openai/gpt-4o-mini")
    parser.add_argument("--skip-telegram", action="store_true", default=True)
    parser.add_argument("--music-dir",    default="music")

    args = parser.parse_args()

    asyncio.run(run_faceless_pipeline(
        topic            = args.topic,
        niche            = args.niche,
        platforms        = args.platforms,
        output_dir       = args.output,
        voice            = args.voice,
        duration_seconds = args.duration,
        orientation      = args.orientation,
        llm_model        = args.model,
        skip_telegram    = args.skip_telegram,
        music_dir        = args.music_dir,
    ))


if __name__ == "__main__":
    main()
