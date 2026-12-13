"""Launch Exousia in the browser via textual-serve."""
import os, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from textual_serve.server import Server

PUBLIC_URL = os.environ.get("PUBLIC_URL", "https://predeficient-mathias-fruited.ngrok-free.dev")

server = Server(
    command=f"{sys.executable} {Path(__file__).parent / 'exousia.py'}",
    host="0.0.0.0",
    port=8080,
    title="EXOUSIA — Creator Brain",
    public_url=PUBLIC_URL,
)

print("EXOUSIA running at http://localhost:8080")
server.serve()
