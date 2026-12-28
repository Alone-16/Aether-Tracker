"""
backend/config.py
Application-wide settings loaded from environment / .env file.
No secrets are stored in this module; they stay in .env which is gitignored.
"""
import os
from pathlib import Path

# Project root is one level above this file (backend/)
ROOT_DIR = Path(__file__).parent.parent.resolve()

DB_PATH       = ROOT_DIR / "data" / "gacha.db"
GAMES_DIR     = ROOT_DIR / "games"
FRONTEND_DIR  = ROOT_DIR / "frontend"
LOGS_DIR      = ROOT_DIR / "logs"

HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", 8000))

ALLOWED_ORIGINS = {
    f"http://{HOST}:{PORT}",
    f"http://localhost:{PORT}",
    "http://127.0.0.1",
    "http://127.0.0.1:80",
    "http://127.0.0.1:8000",
    "http://localhost",
    "http://localhost:80",
    "http://localhost:8000",
    "http://aethertracker.com",
    "http://aethertracker.com:80",
    "http://aethertracker.com:8000",
    "https://aethertracker.com",
    "http://www.aethertracker.com",
    "http://www.aethertracker.com:80",
    "http://www.aethertracker.com:8000",
    "https://www.aethertracker.com",
}

ALLOWED_HOSTS = [
    "127.0.0.1",
    f"127.0.0.1:{PORT}",
    "127.0.0.1:80",
    "localhost",
    f"localhost:{PORT}",
    "localhost:80",
    "aethertracker.com",
    f"aethertracker.com:{PORT}",
    "aethertracker.com:80",
    "www.aethertracker.com",
    f"www.aethertracker.com:{PORT}",
    "www.aethertracker.com:80",
    "*.aethertracker.com",
    "*.localhost",
]

LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO")
DEPLOYED_WEB_URL = os.environ.get("DEPLOYED_WEB_URL", "")

