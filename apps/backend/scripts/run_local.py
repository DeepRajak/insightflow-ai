"""Run the API on this machine with no cloud services.

    python scripts/run_local.py

Uses a SQLite file and a folder under apps/backend/.local instead of Neon, Upstash
and R2. These values win over .env, so a cloud database there is never touched.
The AI key and the Google sign-in keys are still read from .env. Without an AI key,
answers and write-ups fall back to plain wording and questions in chat are unavailable.
Without the Google keys, people sign in with a password only.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
DATA = BACKEND / ".local"
PORT = int(os.environ.get("PORT", "8000"))

os.environ.update({
    "ENVIRONMENT": "development",
    "DATABASE_URL": f"sqlite+aiosqlite:///{(DATA / 'insightflow.db').as_posix()}",
    "SYNC_DATABASE_URL": f"sqlite:///{(DATA / 'insightflow.db').as_posix()}",
    "REDIS_URL": "memory://",
    "STORAGE_BACKEND": "local",
    "LOCAL_STORAGE_DIR": str(DATA / "files"),
    "API_PUBLIC_URL": f"http://localhost:{PORT}",
    "ALLOW_PRIVATE_HOSTS": "true",
})
os.environ.setdefault("FRONTEND_URL", "http://localhost:3000")

# Only these are taken from the project's .env, nothing else.
FROM_ENV_FILE = ("GOOGLE_GEMINI_API_KEY", "ANTHROPIC_API_KEY", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET")
ENV_FILE = BACKEND.parent.parent / ".env"
if ENV_FILE.is_file():
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition("=")
        if key.strip() in FROM_ENV_FILE:
            os.environ.setdefault(key.strip(), value.split(" #")[0].strip().strip("\"'"))

if __name__ == "__main__":
    DATA.mkdir(exist_ok=True)
    os.chdir(BACKEND)
    sys.path.insert(0, str(BACKEND))
    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=PORT)
