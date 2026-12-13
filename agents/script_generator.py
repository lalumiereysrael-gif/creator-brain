"""
Agent 5 — Script Generator
Generates faceless video scripts via OpenRouter LLM.
"""

import json
import os
import requests
from dataclasses import dataclass, field
from pathlib import Path
from typing import List


OPENROUTER_API_URL = "https://openrouter.ai/api/v1/chat/completions"

PLATFORM_HINTS = {
    "youtube_shorts": "60-second YouTube Short. No intro. Hook in first 3 words. Fast.",
    "tiktok":         "30-60 second TikTok. Trend-aware. Punchy. Fast cuts implied.",
    "instagram_reels":"30-60 second Instagram Reel. Visual storytelling. Scene-driven.",
    "youtube_long":   "8-15 minute YouTube video. Full depth. Use clear section markers.",
}

SYSTEM_PROMPT = """You are a scriptwriter for high-retention faceless YouTube/TikTok channels.
Scripts follow the Problem → System → Result arc.
Never use: guru, hack, crush it, skyrocket, literally, amazing, awesome, game-changer.
Always use concrete numbers, specific mechanisms, and earned insight.
Write for intelligent builders who hate fluff. No filler. No padding."""


@dataclass
class ScriptResult:
    topic: str
    title: str
    hook: str
    body: List[str]
    cta: str
    keywords: List[str]
    hashtags: List[str]
    full_text: str
    duration_estimate: int  # seconds


def generate_script(
    topic: str,
    niche: str = "technology",
    duration_seconds: int = 60,
    platform: str = "youtube_shorts",
    model: str = "openai/gpt-4o-mini",
) -> ScriptResult:
    """
    Generate a faceless video script via OpenRouter LLM.

    Args:
        topic: What the video is about.
        niche: Content niche (technology, finance, health, etc.)
        duration_seconds: Target video length.
        platform: Platform format hint.
        model: OpenRouter model ID.

    Returns:
        ScriptResult with all script components.
    """
    api_key = os.environ.get("OPENROUTER_API_KEY", "")
    if not api_key:
        raise EnvironmentError("OPENROUTER_API_KEY not set in environment")

    words_target = int(duration_seconds * 2.5)  # ~2.5 words/sec natural speech
    platform_hint = PLATFORM_HINTS.get(platform, PLATFORM_HINTS["youtube_shorts"])

    user_prompt = f"""Write a faceless video script about: {topic}
Niche: {niche}
Format: {platform_hint}
Target word count: {words_target} words

Return ONLY valid JSON — no markdown fences, no extra text:
{{
  "title": "YouTube-optimized title (max 70 chars, include keyword)",
  "hook": "First 2-3 sentences. Must stop the scroll. Bold claim or surprising fact.",
  "body": [
    "point 1 — specific mechanism or data (1-2 sentences)",
    "point 2 — specific mechanism or data (1-2 sentences)",
    "point 3 — specific mechanism or data (1-2 sentences)",
    "point 4 — specific mechanism or data (1-2 sentences)",
    "point 5 — specific mechanism or data (1-2 sentences)"
  ],
  "cta": "One clear action. Max 20 words. No hype.",
  "keywords": ["keyword1", "keyword2", "keyword3", "keyword4", "keyword5"],
  "hashtags": ["#tag1", "#tag2", "#tag3", "#tag4", "#tag5"]
}}"""

    response = requests.post(
        OPENROUTER_API_URL,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://creator-brain.local",
            "X-Title": "Creator Brain",
        },
        json={
            "model": model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.7,
            "max_tokens": 1200,
        },
        timeout=30,
    )
    response.raise_for_status()

    data = response.json()
    raw = data["choices"][0]["message"]["content"].strip()

    # Strip markdown code fences if LLM added them
    if raw.startswith("```"):
        parts = raw.split("```")
        raw = parts[1] if len(parts) > 1 else raw
        if raw.startswith("json"):
            raw = raw[4:]

    parsed = json.loads(raw.strip())

    # Build full voiceover text
    full_parts = [parsed["hook"]] + parsed["body"] + [parsed["cta"]]
    full_text = " ".join(full_parts)
    duration_estimate = max(10, int(len(full_text.split()) / 2.5))

    print(
        f"[ScriptGen] '{parsed['title']}' "
        f"~{duration_estimate}s / {len(full_text.split())} words"
    )

    return ScriptResult(
        topic=topic,
        title=parsed["title"],
        hook=parsed["hook"],
        body=parsed["body"],
        cta=parsed["cta"],
        keywords=parsed.get("keywords", [topic]),
        hashtags=parsed.get("hashtags", []),
        full_text=full_text,
        duration_estimate=duration_estimate,
    )


# ── CLI ───────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import sys

    topic = " ".join(sys.argv[1:]) if len(sys.argv) > 1 else "how AI is replacing manual workflows"
    result = generate_script(topic)
    print(f"\nTitle  : {result.title}")
    print(f"Hook   : {result.hook}")
    print(f"Body   : {len(result.body)} points")
    print(f"CTA    : {result.cta}")
    print(f"Tags   : {result.keywords}")
    print(f"Script :\n{result.full_text}")
