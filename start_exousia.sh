#!/usr/bin/env bash
# Exousia startup script — runs serve.py + ngrok tunnel
set -e

cd "$(dirname "$0")"

echo "[exousia] Clearing port 8080..."
fuser -k 8080/tcp 2>/dev/null; pkill ngrok 2>/dev/null; sleep 1

echo "[exousia] Starting serve.py..."
python3 serve.py &
SERVE_PID=$!
echo "[exousia] serve.py PID: $SERVE_PID"

sleep 3

echo "[exousia] Starting ngrok tunnel on port 8080..."
ngrok http 8080 --log=stdout

# If ngrok exits, kill serve.py too
kill $SERVE_PID 2>/dev/null
