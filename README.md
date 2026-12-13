# Creator Brain — AI Content Pipeline + Exousia Terminal

A 4-agent AI pipeline that hunts, scores, renders, and approves short-form video clips — controlled through **Exousia**, a full TUI terminal that runs in your browser.

---

## Architecture

```
Raw Video
    │
    ▼
┌─────────────────────────────────────────────────────┐
│  Agent 1 — Clip Hunter                              │
│  faster-whisper transcription → ChromaDB semantic   │
│  scoring → filters clips above brand threshold      │
└──────────────────────┬──────────────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────────────┐
│  Agent 3 — Telegram Approval Gate                   │
│  Brand rules check → sends clip to Telegram →       │
│  waits for ✅ APPROVE / ❌ REJECT inline keyboard   │
└──────────────────────┬──────────────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────────────┐
│  Agent 2 — Visual Producer                          │
│  FFmpeg cut → caption burn (drawtext) → LUT grading │
└──────────────────────┬──────────────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────────────┐
│  Agent 4 — Heatmap Engine                           │
│  OpenCV saliency → attention heatmap → hotspot      │
└─────────────────────────────────────────────────────┘
```

---

## Files

```
creator_brain/
├── brain.py                ← ChromaDB semantic brain (SentenceTransformers)
├── orchestrator.py         ← Full async pipeline runner + CLI
├── brand_constitution.json ← Brand rules, thresholds, color palette
├── exousia.py              ← Textual TUI terminal (4 tabs)
├── serve.py                ← Launch Exousia in browser via textual-serve
├── start_exousia.sh        ← Startup script (serve.py + ngrok)
├── setup.sh                ← Install dependencies + folder structure
└── agents/
    ├── clip_hunter.py      ← Agent 1: Whisper + ChromaDB scoring
    ├── visual_producer.py  ← Agent 2: FFmpeg rendering
    ├── telegram_gate.py    ← Agent 3: Telegram approval bot
    └── heatmap_engine.py   ← Agent 4: OpenCV saliency heatmap
```

---

## Setup

**1. Install dependencies**
```bash
bash setup.sh
```

Or manually:
```bash
pip install faster-whisper chromadb sentence-transformers \
    python-telegram-bot ffmpeg-python pillow opencv-contrib-python \
    textual textual-serve
```

**2. Add corpus files**

Drop `.txt` files into `corpus/` — transcripts, scripts, strategy notes. These are embedded into ChromaDB and used to score every clip semantically.

**3. Configure environment (optional)**

```bash
cp .env.example .env
# Fill in:
# TELEGRAM_BOT_TOKEN=...
# TELEGRAM_CHAT_ID=...
```

---

## Run the Pipeline (CLI)

```bash
python orchestrator.py your_video.mp4 \
    --corpus corpus/ \
    --output output/ \
    --skip-telegram \
    --whisper-model base \
    --device cpu
```

| Flag | Description |
|---|---|
| `--skip-telegram` | Auto-approve all clips (no Telegram gate) |
| `--whisper-model` | `tiny` / `base` / `small` / `medium` / `large-v2` |
| `--device` | `cpu` or `cuda` |
| `--corpus` | Directory of `.txt` brand corpus files |
| `--chroma-db` | ChromaDB storage path |

---

## Exousia Terminal

**In the terminal:**
```bash
python exousia.py
```

**In the browser (via ngrok):**
```bash
# Start the server
python serve.py &

# Open tunnel
ngrok http 8080

# Open in Brave / Chrome
https://your-ngrok-url.ngrok-free.dev
```

### Tabs

| Tab | Function |
|---|---|
| `① DASHBOARD` | Pipeline runs, clips produced, corpus doc count, last run |
| `② RUN` | Paste video path → pick Whisper model → run pipeline → live log |
| `③ CLIPS` | Table of all clips — score, brand check, approval, hotspot, status |
| `④ CORPUS` | Ingest corpus directory → shows indexed files and chunk counts |

**Keyboard shortcuts:** `1–4` switch tabs · `Ctrl+R` run · `F5` refresh · `Ctrl+Q` quit

---

## Run on Startup (systemd)

```bash
# Install service
mkdir -p ~/.config/systemd/user
cp exousia.service ~/.config/systemd/user/

# Enable
systemctl --user daemon-reload
systemctl --user enable exousia
systemctl --user start exousia

# Keep running after logout
loginctl enable-linger $USER
```

Manage:
```bash
systemctl --user status exousia
systemctl --user restart exousia
systemctl --user stop exousia
```

---

## Brand Constitution

`brand_constitution.json` controls the entire pipeline's decision-making:

| Setting | Default | Description |
|---|---|---|
| `brand_score_threshold` | `0.72` | Minimum semantic similarity to pass gate |
| `clip_min_seconds` | `18` | Minimum clip length |
| `clip_max_seconds` | `55` | Maximum clip length |
| `forbidden_words` | 23 words | Words that penalize brand score |
| `required_phrases` | 10 phrases | Expected on-brand language |

---

## Requirements

- Python 3.10+
- FFmpeg with `libfreetype` (`/usr/bin/ffmpeg` on Ubuntu — the system build)
- `opencv-contrib-python` (for saliency heatmaps)
- ngrok account (free tier works) for browser access
