"""Strava OAuth flow: authorize, exchange code, save, load, and auto-refresh tokens."""
from __future__ import annotations

import json
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

import requests

from strava_training_ai.config import (
    STRAVA_AUTH_URL,
    STRAVA_CLIENT_ID,
    STRAVA_CLIENT_SECRET,
    STRAVA_REDIRECT_URI,
    STRAVA_SCOPE,
    STRAVA_TOKEN_URL,
    TOKEN_PATH,
    require_credentials,
)
from strava_training_ai.models import TokenData


def save_tokens(token: TokenData) -> None:
    TOKEN_PATH.write_text(token.model_dump_json(indent=2))
    TOKEN_PATH.chmod(0o600)


def load_tokens() -> TokenData | None:
    if not TOKEN_PATH.exists():
        return None
    try:
        return TokenData.model_validate_json(TOKEN_PATH.read_text())
    except Exception:
        return None


def refresh_tokens(token: TokenData) -> TokenData:
    """Exchange a refresh token for a new access token."""
    resp = requests.post(
        STRAVA_TOKEN_URL,
        data={
            "client_id": STRAVA_CLIENT_ID,
            "client_secret": STRAVA_CLIENT_SECRET,
            "grant_type": "refresh_token",
            "refresh_token": token.refresh_token,
        },
        timeout=15,
    )
    resp.raise_for_status()
    data = resp.json()
    refreshed = TokenData(
        access_token=data["access_token"],
        refresh_token=data["refresh_token"],
        expires_at=data["expires_at"],
        token_type=data.get("token_type", "Bearer"),
        athlete_id=token.athlete_id,
    )
    save_tokens(refreshed)
    return refreshed


def get_valid_token() -> TokenData:
    """Return a valid (non-expired) token, refreshing automatically if needed."""
    token = load_tokens()
    if token is None:
        raise RuntimeError("No tokens found. Run `strava-ai auth` first.")
    if time.time() >= token.expires_at - 60:
        token = refresh_tokens(token)
    return token


# ── OAuth callback server ─────────────────────────────────────────────────────

class _CallbackHandler(BaseHTTPRequestHandler):
    auth_code: str | None = None
    error: str | None = None

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)
        if "code" in params:
            _CallbackHandler.auth_code = params["code"][0]
            body = b"<h2>Authorisation successful. You may close this tab.</h2>"
        else:
            _CallbackHandler.error = params.get("error", ["unknown"])[0]
            body = b"<h2>Authorisation failed. Check the terminal.</h2>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:  # silence request logs
        pass


def run_oauth_flow() -> TokenData:
    """Open browser → receive callback → exchange code → return tokens."""
    require_credentials()

    redirect_uri_parsed = urlparse(STRAVA_REDIRECT_URI)
    port = redirect_uri_parsed.port or 8080

    auth_params = {
        "client_id": STRAVA_CLIENT_ID,
        "redirect_uri": STRAVA_REDIRECT_URI,
        "response_type": "code",
        "approval_prompt": "auto",
        "scope": STRAVA_SCOPE,
    }
    auth_url = f"{STRAVA_AUTH_URL}?{urlencode(auth_params)}"

    print(f"\nOpening Strava authorisation URL:\n{auth_url}\n")
    webbrowser.open(auth_url)

    _CallbackHandler.auth_code = None
    _CallbackHandler.error = None
    server = HTTPServer(("localhost", port), _CallbackHandler)
    server.handle_request()  # block until one request arrives

    if _CallbackHandler.error:
        raise RuntimeError(f"Strava returned error: {_CallbackHandler.error}")
    if not _CallbackHandler.auth_code:
        raise RuntimeError("No authorisation code received.")

    resp = requests.post(
        STRAVA_TOKEN_URL,
        data={
            "client_id": STRAVA_CLIENT_ID,
            "client_secret": STRAVA_CLIENT_SECRET,
            "code": _CallbackHandler.auth_code,
            "grant_type": "authorization_code",
        },
        timeout=15,
    )
    resp.raise_for_status()
    data = resp.json()

    token = TokenData(
        access_token=data["access_token"],
        refresh_token=data["refresh_token"],
        expires_at=data["expires_at"],
        token_type=data.get("token_type", "Bearer"),
        athlete_id=data.get("athlete", {}).get("id"),
    )
    save_tokens(token)
    return token
