"""
Agent 7 — B-roll Fetcher
Downloads stock video clips from Pexels API based on script keywords.
"""

import os
import time
import requests
from pathlib import Path
from typing import List, Optional


PEXELS_VIDEO_API = "https://api.pexels.com/videos/search"


def fetch_broll(
    keywords: List[str],
    total_duration: float,
    output_dir: str,
    orientation: str = "portrait",   # "portrait" for 9:16 / "landscape" for 16:9
    min_clip_duration: int = 5,
    max_clips: int = 8,
) -> List[str]:
    """
    Fetch stock B-roll clips from Pexels for given keywords.

    Downloads clips until enough total duration is covered.
    Skips clips already downloaded (cached by video ID).

    Args:
        keywords: List of search terms (uses them in order).
        total_duration: Minimum total seconds of footage needed.
        output_dir: Where to save downloaded .mp4 files.
        orientation: "portrait" (9:16) or "landscape" (16:9).
        min_clip_duration: Skip clips shorter than this (seconds).
        max_clips: Hard cap on number of clips to download.

    Returns:
        List of local file paths (may be less than max_clips if Pexels has few results).
    """
    api_key = os.environ.get("PEXELS_API_KEY", "")
    if not api_key:
        raise EnvironmentError("PEXELS_API_KEY not set in environment")

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    downloaded: List[str] = []
    seen_ids: set = set()
    total_fetched_duration = 0.0

    for keyword in keywords:
        if len(downloaded) >= max_clips:
            break
        if total_fetched_duration >= total_duration * 1.5:  # 1.5× buffer
            break

        try:
            resp = requests.get(
                PEXELS_VIDEO_API,
                headers={"Authorization": api_key},
                params={
                    "query": keyword,
                    "orientation": orientation,
                    "size": "medium",
                    "per_page": 5,
                    "page": 1,
                },
                timeout=10,
            )
            resp.raise_for_status()
            data = resp.json()

            for video in data.get("videos", []):
                if len(downloaded) >= max_clips:
                    break

                vid_id = video["id"]
                if vid_id in seen_ids:
                    continue
                seen_ids.add(vid_id)

                duration = video.get("duration", 0)
                if duration < min_clip_duration:
                    continue

                # Prefer HD over SD; pick highest width available
                video_files = [
                    f for f in video.get("video_files", [])
                    if f.get("quality") in ("hd", "sd") and f.get("link")
                ]
                if not video_files:
                    continue
                video_files.sort(key=lambda x: x.get("width", 0), reverse=True)
                file_url = video_files[0]["link"]

                out_path = str(output_dir / f"broll_{vid_id}.mp4")

                # Use cached file if it exists and is non-empty
                if Path(out_path).exists() and Path(out_path).stat().st_size > 10_000:
                    downloaded.append(out_path)
                    total_fetched_duration += duration
                    continue

                # Download clip
                dl = requests.get(file_url, stream=True, timeout=90)
                dl.raise_for_status()
                with open(out_path, "wb") as f:
                    for chunk in dl.iter_content(chunk_size=1024 * 1024):
                        f.write(chunk)

                downloaded.append(out_path)
                total_fetched_duration += duration
                print(
                    f"[BrollFetcher] ↓ {Path(out_path).name} "
                    f"({duration}s, keyword='{keyword}')"
                )
                time.sleep(0.3)  # polite rate limit

        except requests.RequestException as e:
            print(f"[BrollFetcher] Request error for '{keyword}': {e}")
        except Exception as e:
            print(f"[BrollFetcher] Unexpected error for '{keyword}': {e}")

    print(
        f"[BrollFetcher] Total: {len(downloaded)} clips, "
        f"~{total_fetched_duration:.0f}s footage"
    )
    return downloaded


# ── CLI ───────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import sys

    keywords = sys.argv[1:] if len(sys.argv) > 1 else ["automation", "technology", "workflow"]
    clips = fetch_broll(keywords=keywords, total_duration=60, output_dir="/tmp/broll_test")
    for c in clips:
        print(f"  {c}")
