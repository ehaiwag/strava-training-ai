"""Tests for stream storage and HR drift analysis."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

from strava_training_ai.analysis import (
    HR_DRIFT_THRESHOLD,
    analyze_activity_streams,
    compute_hr_drift,
    compute_pace_hr_ratio,
)
from strava_training_ai.database import (
    activities_missing_streams,
    fetch_streams,
    get_conn,
    init_db,
    upsert_stream,
)
from tests.test_database import _make_row, upsert_activity


def _tmp_db() -> Path:
    import os
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    return Path(path)


# ── compute_hr_drift ──────────────────────────────────────────────────────────

class TestHrDrift:
    def test_flat_hr_no_drift(self):
        hr = [150.0] * 100
        t = list(range(100))
        drift = compute_hr_drift(hr, t)
        assert drift == pytest.approx(0.0)

    def test_rising_hr_positive_drift(self):
        # first half 140, second half 160
        hr = [140.0] * 50 + [160.0] * 50
        t = list(range(100))
        drift = compute_hr_drift(hr, t)
        assert drift == pytest.approx(160 / 140 - 1)

    def test_too_short_returns_none(self):
        assert compute_hr_drift([150.0] * 10, list(range(10))) is None

    def test_empty_returns_none(self):
        assert compute_hr_drift([], []) is None

    def test_above_threshold_flagged(self):
        hr = [140.0] * 50 + [160.0] * 50  # ~14% drift > 8% threshold
        t = list(range(100))
        drift = compute_hr_drift(hr, t)
        assert drift > HR_DRIFT_THRESHOLD


class TestPaceHrRatio:
    def test_returns_float_with_enough_data(self):
        n = 200
        dist = [float(i) * 3.0 for i in range(n)]    # 3 m/s
        hr = [150.0] * n
        t = list(range(n))
        result = compute_pace_hr_ratio(dist, hr, t, window=60)
        assert result is not None
        assert result > 0

    def test_insufficient_data_returns_none(self):
        assert compute_pace_hr_ratio([0.0] * 10, [150.0] * 10, list(range(10))) is None


# ── analyze_activity_streams ──────────────────────────────────────────────────

class TestAnalyzeActivityStreams:
    def test_with_real_drift(self):
        n = 100
        streams = {
            "heartrate": [140.0] * 50 + [160.0] * 50,
            "time": list(range(n)),
            "distance": [float(i) * 3.0 for i in range(n)],
        }
        result = analyze_activity_streams(streams)
        assert result["has_streams"] is True
        assert result["hr_drift"] is not None
        assert result["hr_drift_flag"] is True
        assert result["data_points"] == n

    def test_empty_streams(self):
        result = analyze_activity_streams({})
        assert result["has_streams"] is False
        assert result["hr_drift"] is None
        assert result["hr_drift_flag"] is False

    def test_flat_hr_no_flag(self):
        n = 100
        streams = {
            "heartrate": [150.0] * n,
            "time": list(range(n)),
            "distance": [float(i) * 3.0 for i in range(n)],
        }
        result = analyze_activity_streams(streams)
        assert result["hr_drift_flag"] is False


# ── stream DB helpers ─────────────────────────────────────────────────────────

class TestStreamDb:
    def test_upsert_and_fetch(self):
        db = _tmp_db()
        init_db(db)
        data = [90, 100, 110, 120]
        with get_conn(db) as conn:
            upsert_stream(conn, 1, "heartrate", data)
        with get_conn(db) as conn:
            streams = fetch_streams(conn, 1)
        assert "heartrate" in streams
        assert streams["heartrate"] == data

    def test_upsert_multiple_types(self):
        db = _tmp_db()
        init_db(db)
        with get_conn(db) as conn:
            upsert_stream(conn, 1, "heartrate", [150] * 10)
            upsert_stream(conn, 1, "cadence", [85] * 10)
        with get_conn(db) as conn:
            streams = fetch_streams(conn, 1)
        assert set(streams.keys()) == {"heartrate", "cadence"}

    def test_upsert_overwrites(self):
        db = _tmp_db()
        init_db(db)
        with get_conn(db) as conn:
            upsert_stream(conn, 1, "heartrate", [140] * 5)
        with get_conn(db) as conn:
            upsert_stream(conn, 1, "heartrate", [160] * 5)
        with get_conn(db) as conn:
            streams = fetch_streams(conn, 1)
        assert streams["heartrate"] == [160] * 5

    def test_fetch_empty_activity(self):
        db = _tmp_db()
        init_db(db)
        with get_conn(db) as conn:
            streams = fetch_streams(conn, 999)
        assert streams == {}

    def test_activities_missing_streams(self):
        db = _tmp_db()
        init_db(db)
        row = _make_row(id=1, start_date="2026-06-23T06:00:00Z")
        with get_conn(db) as conn:
            upsert_activity(conn, row)
        # no streams inserted yet — should appear in missing list
        with get_conn(db) as conn:
            missing = activities_missing_streams(conn, "2026-06-01T00:00:00Z")
        assert any(m["id"] == 1 for m in missing)

    def test_activities_missing_streams_excludes_complete(self):
        db = _tmp_db()
        init_db(db)
        row = _make_row(id=1, start_date="2026-06-23T06:00:00Z")
        with get_conn(db) as conn:
            upsert_activity(conn, row)
            upsert_stream(conn, 1, "heartrate", [150] * 20)
        with get_conn(db) as conn:
            missing = activities_missing_streams(conn, "2026-06-01T00:00:00Z")
        assert not any(m["id"] == 1 for m in missing)
