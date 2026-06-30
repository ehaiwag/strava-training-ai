"""Tests for analysis: aggregation, risk heuristics, recommendations."""
from __future__ import annotations

import pytest

from strava_training_ai.analysis import (
    EASY_HR_RATIO,
    HARD_HR_RATIO,
    aggregate_week,
    check_risks,
    classify_run,
    format_duration,
    format_pace,
    generate_recommendation,
    pace_per_km,
)


# ── helpers ───────────────────────────────────────────────────────────────────

def _run(
    id: int = 1,
    date: str = "2026-06-23T06:00:00Z",
    sport_type: str = "Run",
    distance_m: float = 10_000.0,
    moving_time_s: int = 3000,
    elevation_m: float = 50.0,
    avg_hr: float | None = 145.0,
    max_hr: float | None = 175.0,
) -> dict:
    return {
        "id": id,
        "name": f"Run {id}",
        "type": "Run",
        "sport_type": sport_type,
        "start_date": date,
        "start_date_local": date,
        "distance_m": distance_m,
        "moving_time_s": moving_time_s,
        "elapsed_time_s": moving_time_s + 60,
        "total_elevation_gain_m": elevation_m,
        "average_speed_mps": distance_m / moving_time_s if moving_time_s else 0,
        "max_speed_mps": 4.5,
        "average_heartrate": avg_hr,
        "max_heartrate": max_hr,
        "average_cadence": None,
        "average_watts": None,
        "kilojoules": None,
        "suffer_score": None,
        "perceived_exertion": None,
        "gear_id": None,
        "raw_json": "{}",
    }


# ── classify_run ──────────────────────────────────────────────────────────────

class TestClassifyRun:
    def test_hard(self):
        assert classify_run(160.0, 175.0) == "hard"

    def test_easy(self):
        assert classify_run(120.0, 175.0) == "easy"

    def test_moderate(self):
        assert classify_run(140.0, 175.0) == "moderate"

    def test_no_hr(self):
        assert classify_run(None, 175.0) == "unknown"
        assert classify_run(145.0, None) == "unknown"
        assert classify_run(None, None) == "unknown"

    def test_zero_max_hr(self):
        assert classify_run(145.0, 0.0) == "unknown"


# ── pace / format helpers ─────────────────────────────────────────────────────

class TestPaceHelpers:
    def test_pace_10km_50min(self):
        assert pace_per_km(10_000.0, 3000) == pytest.approx(300.0)

    def test_pace_zero_distance(self):
        assert pace_per_km(0.0, 600) is None

    def test_pace_tiny_distance(self):
        assert pace_per_km(50.0, 30) is None

    def test_format_pace_round(self):
        assert format_pace(300.0) == "5:00"

    def test_format_pace_fractional(self):
        assert format_pace(330.0) == "5:30"

    def test_format_duration_minutes(self):
        assert format_duration(1800) == "30m 00s"

    def test_format_duration_hours(self):
        assert format_duration(3665) == "1h 01m"


# ── aggregate_week ────────────────────────────────────────────────────────────

class TestAggregateWeek:
    def test_single_run(self):
        activities = [_run(id=1, distance_m=10_000, moving_time_s=3000)]
        stats = aggregate_week(activities, "2026-06-23", "2026-06-29")
        assert stats.run_count == 1
        assert stats.total_distance_km == pytest.approx(10.0)
        assert stats.total_moving_time_s == 3000

    def test_non_run_excluded(self):
        activities = [
            _run(id=1, sport_type="Run"),
            _run(id=2, sport_type="Badminton"),
            _run(id=3, sport_type="Walk"),
        ]
        stats = aggregate_week(activities, "2026-06-23", "2026-06-29")
        assert stats.run_count == 1

    def test_short_run_excluded(self):
        activities = [_run(id=1, distance_m=500)]
        stats = aggregate_week(activities, "2026-06-23", "2026-06-29")
        assert stats.run_count == 0

    def test_trailrun_included(self):
        activities = [_run(id=1, sport_type="TrailRun", distance_m=20_000)]
        stats = aggregate_week(activities, "2026-06-23", "2026-06-29")
        assert stats.run_count == 1

    def test_long_run_detected(self):
        activities = [
            _run(id=1, distance_m=8_000),
            _run(id=2, distance_m=20_000),
            _run(id=3, distance_m=10_000),
        ]
        stats = aggregate_week(activities, "2026-06-23", "2026-06-29")
        assert stats.long_run is not None
        assert stats.long_run.distance_km == pytest.approx(20.0)

    def test_hard_easy_counts(self):
        activities = [
            _run(id=1, avg_hr=160.0, max_hr=175.0),  # hard
            _run(id=2, avg_hr=120.0, max_hr=175.0),  # easy
            _run(id=3, avg_hr=140.0, max_hr=175.0),  # moderate
        ]
        stats = aggregate_week(activities, "2026-06-23", "2026-06-29")
        assert stats.hard_run_count == 1
        assert stats.easy_run_count == 1

    def test_average_hr(self):
        activities = [
            _run(id=1, avg_hr=140.0),
            _run(id=2, avg_hr=160.0),
        ]
        stats = aggregate_week(activities, "2026-06-23", "2026-06-29")
        assert stats.average_hr == pytest.approx(150.0)

    def test_empty_activities(self):
        stats = aggregate_week([], "2026-06-23", "2026-06-29")
        assert stats.run_count == 0
        assert stats.total_distance_km == 0.0
        assert stats.long_run is None


# ── check_risks ───────────────────────────────────────────────────────────────

class TestCheckRisks:
    def _week(self, km: float, hard: int = 0, runs: list | None = None) -> object:
        activities = runs or [_run(id=i + 1, distance_m=km / 3 * 1000) for i in range(3)]
        stats = aggregate_week(activities, "2026-06-23", "2026-06-29")
        stats.total_distance_km = km
        stats.hard_run_count = hard
        return stats

    def test_distance_increase_flag(self):
        prev = self._week(40.0)
        curr = self._week(50.0)  # 25% increase
        check_risks(curr, prev, None)
        assert any("jumped" in r for r in curr.risks)

    def test_no_flag_within_limit(self):
        prev = self._week(40.0)
        curr = self._week(45.0)  # 12.5% — under 15%
        check_risks(curr, prev, None)
        assert not any("jumped" in r for r in curr.risks)

    def test_long_run_ratio_flag(self):
        activities = [
            _run(id=1, distance_m=20_000),
            _run(id=2, distance_m=5_000),
            _run(id=3, distance_m=5_000),
        ]
        stats = aggregate_week(activities, "2026-06-23", "2026-06-29")
        check_risks(stats, None, None)
        # long run = 20 km, total = 30 km → 67% > 35%
        assert any("35%" in r for r in stats.risks)

    def test_too_many_hard_sessions(self):
        hard_run = _run(id=1, avg_hr=160.0, max_hr=175.0)
        activities = [
            {**hard_run, "id": i, "name": f"Hard {i}"}
            for i in range(1, 4)
        ]
        stats = aggregate_week(activities, "2026-06-23", "2026-06-29")
        check_risks(stats, None, None)
        assert any("hard" in r.lower() for r in stats.risks)

    def test_no_easy_runs_flag(self):
        activities = [
            _run(id=i, avg_hr=160.0, max_hr=175.0)
            for i in range(1, 4)
        ]
        stats = aggregate_week(activities, "2026-06-23", "2026-06-29")
        check_risks(stats, None, None)
        assert any("easy" in r.lower() for r in stats.risks)

    def test_hard_sessions_too_close(self):
        activities = [
            _run(id=1, date="2026-06-23T06:00:00Z", avg_hr=160.0, max_hr=175.0),
            _run(id=2, date="2026-06-24T06:00:00Z", avg_hr=160.0, max_hr=175.0),
        ]
        stats = aggregate_week(activities, "2026-06-23", "2026-06-29")
        check_risks(stats, None, None)
        assert any("48h" in r for r in stats.risks)

    def test_clean_week_no_risks(self):
        # long run = 8 km, total = 8+8+8 = 24 km → 33% < 35% threshold — no flags
        activities = [
            _run(id=1, date="2026-06-23T06:00:00Z", distance_m=8_000, avg_hr=160.0, max_hr=175.0),
            _run(id=2, date="2026-06-25T06:00:00Z", distance_m=8_000, avg_hr=120.0, max_hr=175.0),
            _run(id=3, date="2026-06-27T06:00:00Z", distance_m=8_000, avg_hr=130.0, max_hr=175.0),
        ]
        prev_activities = [
            _run(id=10, distance_m=8_000),
            _run(id=11, distance_m=8_000),
            _run(id=12, distance_m=8_000),
        ]
        stats = aggregate_week(activities, "2026-06-23", "2026-06-29")
        prev = aggregate_week(prev_activities, "2026-06-16", "2026-06-22")
        check_risks(stats, prev, 24.0)
        assert len(stats.risks) == 0


# ── generate_recommendation ───────────────────────────────────────────────────

class TestGenerateRecommendation:
    def test_returns_list(self):
        activities = [_run(id=1, distance_m=10_000)]
        stats = aggregate_week(activities, "2026-06-23", "2026-06-29")
        recs = generate_recommendation(stats, None)
        assert isinstance(recs, list)
        assert len(recs) >= 1

    def test_risky_week_advises_caution(self):
        activities = [_run(id=1, distance_m=10_000)]
        stats = aggregate_week(activities, "2026-06-23", "2026-06-29")
        stats.risks = ["Something risky detected."]
        recs = generate_recommendation(stats, None)
        assert any("risk" in r.lower() for r in recs)
