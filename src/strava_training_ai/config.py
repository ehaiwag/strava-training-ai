"""Paths and environment configuration."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# ── local data directory ──────────────────────────────────────────────────────
STRAVA_AI_DIR = Path(os.environ.get("STRAVA_AI_DIR", Path.home() / ".strava-ai"))
STRAVA_AI_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = STRAVA_AI_DIR / "strava.db"
TOKEN_PATH = STRAVA_AI_DIR / "tokens.json"
REPORTS_DIR = STRAVA_AI_DIR / "reports"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)

# ── Strava app credentials (from .env) ────────────────────────────────────────
STRAVA_CLIENT_ID: str = os.environ.get("STRAVA_CLIENT_ID", "")
STRAVA_CLIENT_SECRET: str = os.environ.get("STRAVA_CLIENT_SECRET", "")
STRAVA_REDIRECT_URI: str = os.environ.get(
    "STRAVA_REDIRECT_URI", "http://localhost:8080/callback"
)

STRAVA_AUTH_URL = "https://www.strava.com/oauth/authorize"
STRAVA_TOKEN_URL = "https://www.strava.com/oauth/token"
STRAVA_API_BASE = "https://www.strava.com/api/v3"
STRAVA_SCOPE = "read,activity:read_all"


def require_credentials() -> None:
    """Raise if client credentials are missing."""
    if not STRAVA_CLIENT_ID or not STRAVA_CLIENT_SECRET:
        raise RuntimeError(
            "STRAVA_CLIENT_ID and STRAVA_CLIENT_SECRET must be set in .env"
        )
