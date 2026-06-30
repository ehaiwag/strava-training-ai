"""Thin HTTP client for the Strava v3 API."""
from __future__ import annotations

from typing import Any

import requests

from strava_training_ai.auth import get_valid_token
from strava_training_ai.config import STRAVA_API_BASE


class StravaClient:
    def __init__(self) -> None:
        self._session = requests.Session()

    def _headers(self) -> dict[str, str]:
        token = get_valid_token()
        return {"Authorization": f"Bearer {token.access_token}"}

    def get_athlete(self) -> dict[str, Any]:
        resp = self._session.get(
            f"{STRAVA_API_BASE}/athlete",
            headers=self._headers(),
            timeout=15,
        )
        resp.raise_for_status()
        return resp.json()

    def list_activities(
        self,
        after: int,
        per_page: int = 100,
        page: int = 1,
    ) -> list[dict[str, Any]]:
        """Return a page of activities after a given Unix timestamp."""
        resp = self._session.get(
            f"{STRAVA_API_BASE}/athlete/activities",
            headers=self._headers(),
            params={"after": after, "per_page": per_page, "page": page},
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json()

    def list_all_activities_since(self, after: int) -> list[dict[str, Any]]:
        """Fetch all pages of activities since a Unix timestamp."""
        all_activities: list[dict[str, Any]] = []
        page = 1
        while True:
            batch = self.list_activities(after=after, per_page=100, page=page)
            if not batch:
                break
            all_activities.extend(batch)
            if len(batch) < 100:
                break
            page += 1
        return all_activities

    # Strava stream types we care about
    STREAM_KEYS = (
        "time,distance,heartrate,cadence,velocity_smooth,"
        "altitude,moving,grade_smooth,watts,temp"
    )

    def get_activity_streams(self, activity_id: int) -> dict[str, Any]:
        """Return streams keyed by type, or {} if not available."""
        resp = self._session.get(
            f"{STRAVA_API_BASE}/activities/{activity_id}/streams",
            headers=self._headers(),
            params={"keys": self.STREAM_KEYS, "key_by_type": True},
            timeout=30,
        )
        if resp.status_code == 404:
            return {}
        resp.raise_for_status()
        return resp.json()
