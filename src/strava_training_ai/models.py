"""Pydantic models for Strava data."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class TokenData(BaseModel):
    access_token: str
    refresh_token: str
    expires_at: int  # unix timestamp
    token_type: str = "Bearer"
    athlete_id: int | None = None


class Activity(BaseModel):
    id: int
    name: str
    type: str = ""
    sport_type: str = ""
    start_date: str = ""
    start_date_local: str = ""
    timezone: str = ""
    distance_m: float = Field(default=0.0, alias="distance")
    moving_time_s: int = Field(default=0, alias="moving_time")
    elapsed_time_s: int = Field(default=0, alias="elapsed_time")
    total_elevation_gain_m: float = Field(default=0.0, alias="total_elevation_gain")
    average_speed_mps: float = Field(default=0.0, alias="average_speed")
    max_speed_mps: float = Field(default=0.0, alias="max_speed")
    average_heartrate: float | None = None
    max_heartrate: float | None = None
    average_cadence: float | None = None
    average_watts: float | None = None
    kilojoules: float | None = None
    suffer_score: int | None = None
    perceived_exertion: float | None = None
    gear_id: str | None = None

    model_config = {"populate_by_name": True}

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> "Activity":
        return cls.model_validate(data)


class ActivityRow(BaseModel):
    """Flat representation stored in SQLite (no alias magic)."""
    id: int
    name: str
    type: str
    sport_type: str
    start_date: str
    start_date_local: str
    timezone: str
    distance_m: float
    moving_time_s: int
    elapsed_time_s: int
    total_elevation_gain_m: float
    average_speed_mps: float
    max_speed_mps: float
    average_heartrate: float | None
    max_heartrate: float | None
    average_cadence: float | None
    average_watts: float | None
    kilojoules: float | None
    suffer_score: int | None
    perceived_exertion: float | None
    gear_id: str | None
    raw_json: str  # original API response


class WeeklySummary(BaseModel):
    week_start: str
    week_end: str
    total_distance_km: float
    total_moving_time_h: float
    total_elevation_gain_m: float
    run_count: int
    hard_run_count: int
    easy_run_count: int
    long_run_distance_km: float
    average_hr: float | None
    max_hr: float | None
    notes_json: str = "{}"
