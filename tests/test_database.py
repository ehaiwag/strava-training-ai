"""Tests for database schema initialisation and upsert logic."""
from __future__ import annotations

import json
import sqlite3
import tempfile
from pathlib import Path

import pytest

from strava_training_ai.database import (
    count_activities,
    fetch_activities_since,
    get_conn,
    init_db,
    upsert_activity,
)
from strava_training_ai.models import ActivityRow


def _tmp_db() -> Path:
    fd, path = tempfile.mkstemp(suffix=".db")
    import os
    os.close(fd)
    return Path(path)


def _make_row(**overrides) -> ActivityRow:
    defaults = dict(
        id=1,
        name="Morning Run",
        type="Run",
        sport_type="Run",
        start_date="2026-06-23T06:00:00Z",
        start_date_local="2026-06-23T08:00:00+02:00",
        timezone="Europe/Berlin",
        distance_m=10_000.0,
        moving_time_s=3000,
        elapsed_time_s=3100,
        total_elevation_gain_m=50.0,
        average_speed_mps=3.33,
        max_speed_mps=4.5,
        average_heartrate=145.0,
        max_heartrate=165.0,
        average_cadence=None,
        average_watts=None,
        kilojoules=None,
        suffer_score=42,
        perceived_exertion=None,
        gear_id=None,
        raw_json="{}",
    )
    defaults.update(overrides)
    return ActivityRow(**defaults)


class TestInitDb:
    def test_creates_tables(self):
        db = _tmp_db()
        init_db(db)
        with get_conn(db) as conn:
            tables = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
        assert "activities" in tables
        assert "streams" in tables
        assert "weekly_summaries" in tables

    def test_idempotent(self):
        db = _tmp_db()
        init_db(db)
        init_db(db)  # should not raise


class TestUpsertActivity:
    def test_insert(self):
        db = _tmp_db()
        init_db(db)
        row = _make_row()
        with get_conn(db) as conn:
            upsert_activity(conn, row)
            assert count_activities(conn) == 1

    def test_upsert_updates_name(self):
        db = _tmp_db()
        init_db(db)
        row = _make_row(name="Morning Run")
        with get_conn(db) as conn:
            upsert_activity(conn, row)

        updated = _make_row(name="Evening Run")
        with get_conn(db) as conn:
            upsert_activity(conn, updated)
            assert count_activities(conn) == 1
            stored = conn.execute("SELECT name FROM activities WHERE id=1").fetchone()
            assert stored[0] == "Evening Run"

    def test_multiple_activities(self):
        db = _tmp_db()
        init_db(db)
        with get_conn(db) as conn:
            for i in range(1, 6):
                upsert_activity(conn, _make_row(id=i, name=f"Run {i}"))
            assert count_activities(conn) == 5

    def test_null_heartrate_stored(self):
        db = _tmp_db()
        init_db(db)
        row = _make_row(average_heartrate=None, max_heartrate=None)
        with get_conn(db) as conn:
            upsert_activity(conn, row)
            stored = conn.execute(
                "SELECT average_heartrate FROM activities WHERE id=1"
            ).fetchone()
            assert stored[0] is None


class TestFetchActivitiesSince:
    def test_returns_after_since(self):
        db = _tmp_db()
        init_db(db)
        with get_conn(db) as conn:
            upsert_activity(conn, _make_row(id=1, start_date="2026-06-20T06:00:00Z"))
            upsert_activity(conn, _make_row(id=2, start_date="2026-06-25T06:00:00Z"))

        with get_conn(db) as conn:
            rows = fetch_activities_since(conn, "2026-06-22T00:00:00Z")
        assert len(rows) == 1
        assert rows[0]["id"] == 2

    def test_empty_when_no_match(self):
        db = _tmp_db()
        init_db(db)
        with get_conn(db) as conn:
            upsert_activity(conn, _make_row(id=1, start_date="2026-06-01T06:00:00Z"))
        with get_conn(db) as conn:
            rows = fetch_activities_since(conn, "2026-06-22T00:00:00Z")
        assert rows == []

    def test_ordered_descending(self):
        db = _tmp_db()
        init_db(db)
        with get_conn(db) as conn:
            upsert_activity(conn, _make_row(id=1, start_date="2026-06-23T06:00:00Z"))
            upsert_activity(conn, _make_row(id=2, start_date="2026-06-24T06:00:00Z"))
            upsert_activity(conn, _make_row(id=3, start_date="2026-06-25T06:00:00Z"))

        with get_conn(db) as conn:
            rows = fetch_activities_since(conn, "2026-06-01T00:00:00Z")
        dates = [r["start_date"] for r in rows]
        assert dates == sorted(dates, reverse=True)
