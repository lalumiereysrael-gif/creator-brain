#!/usr/bin/env bash
# Creator Brain — Setup Script
# Creates Drive folder structure and writes .env.example

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# ---------------------------------------------------------------------------
# Drive folder structure
# ---------------------------------------------------------------------------
DRIVE_BASE="${1:-${SCRIPT_DIR}/CreatorBrain}"

echo "[setup] Creating Drive folder structure at: ${DRIVE_BASE}"

mkdir -p "${DRIVE_BASE}/corpus"
mkdir -p "${DRIVE_BASE}/fonts"
mkdir -p "${DRIVE_BASE}/luts"
mkdir -p "${DRIVE_BASE}/output"
mkdir -p "${DRIVE_BASE}/chroma_db"
mkdir -p "${DRIVE_BASE}/heatmaps"
mkdir -p "${DRIVE_BASE}/logs"

echo "[setup] Folder structure created:"
find "${DRIVE_BASE}" -type d | sort | sed 's|^|  |'

# ---------------------------------------------------------------------------
# .env.example
# ---------------------------------------------------------------------------
ENV_EXAMPLE="${SCRIPT_DIR}/.env.example"

cat > "${ENV_EXAMPLE}" << 'EOF'
# Creator Brain — Environment Variables
# Copy this file to .env and fill in real values.
# Never commit .env to version control.

# ----- Telegram Approval Gate -----
# Get from @BotFather on Telegram
TELEGRAM_BOT_TOKEN=your_bot_token_here

# Your personal Telegram chat ID (get from @userinfobot)
TELEGRAM_CHAT_ID=your_chat_id_here

# ----- Paths -----
# Base directory for Drive-synced folders
DRIVE_BASE=/path/to/CreatorBrain

# Path to .ttf font file for caption rendering (optional)
# If blank, FFmpeg built-in font is used
BRAND_FONT_PATH=/path/to/CreatorBrain/fonts/SpaceGrotesk-Bold.ttf

# Path to .cube LUT file for colour grading (optional)
# If blank, clips are not colour-graded
LUT_PATH=/path/to/CreatorBrain/luts/cinematic.cube

# Path to brand_constitution.json (default: same dir as orchestrator.py)
CONSTITUTION_PATH=/path/to/creator_brain/brand_constitution.json

# ----- ChromaDB -----
# Directory for ChromaDB persistence files
CHROMA_DB_PATH=/path/to/CreatorBrain/chroma_db

# ----- Whisper (faster-whisper) -----
# Model size: tiny | base | small | medium | large-v2 | large-v3
# Larger = more accurate but slower; base is good for CPU
WHISPER_MODEL=base

# Transcription device: cpu | cuda
WHISPER_DEVICE=cpu

# ----- Sentence Transformers -----
# ChromaDB embedding model — cached in ~/.cache/huggingface/
EMBED_MODEL=all-MiniLM-L6-v2

# ----- Colab / Google Drive -----
# Colab notebook Drive folder ID (for uploads)
COLAB_FOLDER_ID=1YgJZ2dyhRkAWbn3viyViA7g1vizIflnQ
EOF

echo ""
echo "[setup] .env.example written to: ${ENV_EXAMPLE}"
echo ""
echo "[setup] Next steps:"
echo "  1. cp ${ENV_EXAMPLE} ${SCRIPT_DIR}/.env"
echo "  2. Fill in TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID"
echo "  3. pip install faster-whisper chromadb sentence-transformers \\"
echo "       python-telegram-bot ffmpeg-python pillow opencv-contrib-python"
echo "  4. python orchestrator.py <your_video.mp4> --skip-telegram (first test)"
echo "  5. Add .txt files to ${DRIVE_BASE}/corpus/ for semantic scoring"
echo ""
echo "[setup] Installing Python dependencies..."
pip install \
    faster-whisper chromadb sentence-transformers \
    python-telegram-bot ffmpeg-python pillow opencv-contrib-python \
    textual textual-serve \
    edge-tts requests \
    google-api-python-client google-auth-oauthlib \
    playwright

echo "[setup] Installing Playwright browsers..."
playwright install chromium

echo ""
echo "[setup] Faceless pipeline dependencies installed."
echo "  → edge-tts    : voiceover (free, no API key)"
echo "  → playwright  : TikTok / Instagram / Facebook upload"
echo "  → google APIs : YouTube upload (needs client_secrets.json)"
echo ""
echo "[setup] Done."
