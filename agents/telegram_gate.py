"""
Agent 3 — Telegram Approval Gate
Brand rules checker + async Telegram bot for clip approval/rejection.
"""

import asyncio
import os
import re
from pathlib import Path
from typing import Optional

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
)


# ---------------------------------------------------------------------------
# Brand Rules Checker
# ---------------------------------------------------------------------------

class BrandRulesChecker:
    """
    Checks a transcript/caption against the brand constitution rules.
    Returns a 0-1 score and list of human-readable violations.
    """

    def check(self, text: str, constitution: dict) -> tuple[float, list[str]]:
        """
        Args:
            text: The clip transcript or caption to evaluate.
            constitution: Loaded brand_constitution.json dict.

        Returns:
            (score: float 0-1, violations: list[str])
            score 1.0 = fully on-brand, 0.0 = reject immediately.
        """
        violations = []
        penalty = 0.0
        text_lower = text.lower()

        # --- Forbidden words (each costs 0.10, capped at 0.50) ---
        forbidden = constitution.get("forbidden_words", [])
        found_forbidden = []
        for word in forbidden:
            pattern = r"\b" + re.escape(word.lower()) + r"\b"
            if re.search(pattern, text_lower):
                found_forbidden.append(word)
                penalty += 0.10

        if found_forbidden:
            penalty = min(penalty, 0.50)
            violations.append(
                f"Forbidden words detected: {', '.join(found_forbidden)}"
            )

        # --- Required phrases check (missing = -0.05 each, max -0.20) ---
        required = constitution.get("required_phrases", [])
        required_found = 0
        for phrase in required:
            if phrase.lower() in text_lower:
                required_found += 1

        if required and required_found == 0:
            rp_penalty = min(0.20, len(required) * 0.05)
            penalty += rp_penalty
            violations.append(
                f"No required brand phrases found (checked {len(required)} phrases)"
            )
        elif required and required_found < len(required) * 0.3:
            violations.append(
                f"Low required phrase coverage: {required_found}/{len(required)} present"
            )

        # --- Tone check: detect over-casual / hype language ---
        hype_patterns = [
            r"\bwow\b", r"\binsane\b", r"\bunbelievable\b",
            r"\bblew my mind\b", r"\bno way\b", r"!!+",
        ]
        hype_hits = []
        for pat in hype_patterns:
            if re.search(pat, text_lower):
                hype_hits.append(pat.strip(r"\b"))

        if hype_hits:
            penalty += 0.10
            violations.append(
                f"Hype/casual tone detected: {', '.join(hype_hits)}"
            )

        # --- Length check: empty or extremely short clips ---
        if len(text.strip()) < 20:
            penalty += 0.20
            violations.append("Caption/transcript too short (<20 chars)")

        # --- Compute final score ---
        score = max(0.0, min(1.0, 1.0 - penalty))

        return round(score, 3), violations


# ---------------------------------------------------------------------------
# Approval State Store (in-memory, sufficient for single-process use)
# ---------------------------------------------------------------------------

class ApprovalStore:
    """Thread-safe in-memory store for pending approvals."""

    def __init__(self):
        self._pending: dict[str, dict] = {}
        self._results: dict[str, str] = {}  # clip_id → "approved" | "rejected"

    def add(self, clip_id: str, data: dict):
        self._pending[clip_id] = data

    def get(self, clip_id: str) -> Optional[dict]:
        return self._pending.get(clip_id)

    def resolve(self, clip_id: str, decision: str):
        self._pending.pop(clip_id, None)
        self._results[clip_id] = decision

    def get_result(self, clip_id: str) -> Optional[str]:
        return self._results.get(clip_id)

    def all_pending(self) -> list[str]:
        return list(self._pending.keys())


_store = ApprovalStore()


# ---------------------------------------------------------------------------
# Telegram Gate
# ---------------------------------------------------------------------------

class TelegramGate:
    """
    Async Telegram bot that sends clips for human approval.

    Environment variables required:
        TELEGRAM_BOT_TOKEN — bot token from @BotFather
        TELEGRAM_CHAT_ID   — your personal or group chat ID
    """

    def __init__(self):
        self.token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
        self.chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")

        if not self.token:
            raise EnvironmentError(
                "TELEGRAM_BOT_TOKEN is not set. "
                "Create a bot via @BotFather and set the env var."
            )
        if not self.chat_id:
            raise EnvironmentError(
                "TELEGRAM_CHAT_ID is not set. "
                "Find your chat ID via @userinfobot and set the env var."
            )

        self.app = Application.builder().token(self.token).build()
        self._register_handlers()

    def _register_handlers(self):
        self.app.add_handler(CallbackQueryHandler(self._handle_decision))
        self.app.add_handler(CommandHandler("status", self._handle_status))

    # -----------------------------------------------------------------------
    # Send for approval
    # -----------------------------------------------------------------------

    async def send_for_approval(
        self,
        clip_path: str,
        caption: str,
        score: float,
        violations: list[str],
        timeout_seconds: int = 300,
    ) -> str:
        """
        Send a clip to Telegram for human review.

        Returns "approved" or "rejected" (or "timeout" if no response).
        """
        clip_id = Path(clip_path).stem

        violation_text = (
            "\n".join(f"⚠ {v}" for v in violations)
            if violations
            else "✅ No violations"
        )

        message_text = (
            f"🎬 *Clip Review Request*\n\n"
            f"*ID:* `{clip_id}`\n"
            f"*Brand Score:* `{score:.3f}`\n\n"
            f"*Caption:*\n_{caption[:300]}_\n\n"
            f"*Brand Check:*\n{violation_text}"
        )

        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("✅ APPROVE", callback_data=f"approve:{clip_id}"),
                InlineKeyboardButton("❌ REJECT",  callback_data=f"reject:{clip_id}"),
            ]
        ])

        # Store pending state
        _store.add(clip_id, {
            "clip_path": clip_path,
            "caption": caption,
            "score": score,
            "violations": violations,
        })

        # Send video or fallback to text if file not found / too large
        bot = self.app.bot
        try:
            if Path(clip_path).exists() and Path(clip_path).stat().st_size < 50 * 1024 * 1024:
                with open(clip_path, "rb") as f:
                    await bot.send_video(
                        chat_id=self.chat_id,
                        video=f,
                        caption=message_text,
                        parse_mode="Markdown",
                        reply_markup=keyboard,
                    )
            else:
                await bot.send_message(
                    chat_id=self.chat_id,
                    text=message_text + f"\n\n📁 `{clip_path}`",
                    parse_mode="Markdown",
                    reply_markup=keyboard,
                )
        except Exception as e:
            print(f"[TelegramGate] Send error: {e}")
            await bot.send_message(
                chat_id=self.chat_id,
                text=message_text + f"\n\n📁 `{clip_path}` _(send failed: {e})_",
                parse_mode="Markdown",
                reply_markup=keyboard,
            )

        # Poll for result
        elapsed = 0
        poll_interval = 2
        while elapsed < timeout_seconds:
            result = _store.get_result(clip_id)
            if result:
                print(f"[TelegramGate] {clip_id} → {result.upper()}")
                return result
            await asyncio.sleep(poll_interval)
            elapsed += poll_interval

        print(f"[TelegramGate] Timeout waiting for decision on {clip_id}")
        _store.resolve(clip_id, "timeout")
        return "timeout"

    # -----------------------------------------------------------------------
    # Handlers
    # -----------------------------------------------------------------------

    async def _handle_decision(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ):
        query = update.callback_query
        await query.answer()

        data = query.data or ""
        if ":" not in data:
            return

        action, clip_id = data.split(":", 1)

        if action not in ("approve", "reject"):
            return

        decision = "approved" if action == "approve" else "rejected"
        _store.resolve(clip_id, decision)

        icon = "✅" if decision == "approved" else "❌"
        await query.edit_message_reply_markup(reply_markup=None)
        await query.message.reply_text(
            f"{icon} *{clip_id}* marked as *{decision.upper()}*",
            parse_mode="Markdown",
        )

    async def _handle_status(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ):
        pending = _store.all_pending()
        if pending:
            text = f"⏳ Pending approvals ({len(pending)}):\n" + "\n".join(
                f"  • `{p}`" for p in pending
            )
        else:
            text = "✅ No clips pending approval."

        await update.message.reply_text(text, parse_mode="Markdown")

    # -----------------------------------------------------------------------
    # Start / stop polling (for standalone use)
    # -----------------------------------------------------------------------

    def run_polling(self):
        """Start the bot in polling mode (blocking). Use for standalone testing."""
        print("[TelegramGate] Starting polling mode...")
        self.app.run_polling()

    async def start(self):
        """Initialize the bot application (call before send_for_approval in async context)."""
        await self.app.initialize()
        await self.app.start()

    async def stop(self):
        """Gracefully stop the bot application."""
        await self.app.stop()
        await self.app.shutdown()


# ---------------------------------------------------------------------------
# CLI — standalone brand check
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import json
    import sys

    checker = BrandRulesChecker()

    with open("../brand_constitution.json") as f:
        const = json.load(f)

    test_text = sys.argv[1] if len(sys.argv) > 1 else (
        "Here is the system I built to generate real numbers from AI automation. "
        "The framework is built on execution over theory."
    )

    score, violations = checker.check(test_text, const)
    print(f"Brand score: {score}")
    print(f"Violations: {violations or ['None']}")
