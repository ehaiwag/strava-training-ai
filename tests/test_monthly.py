"""Tests for monthly aggregation and report rendering."""
from __future__ import annotations

import pytest

from strava_training_ai.analysis import (
    aggregate_month,
    check_month_risks,
)
from strava_training_ai.reports import render_monthly_report


# ── helpers ───────────────────────────────────────────────────────────────────

def _run(
    id: int,
    date: str,
    sport_type: str = "Run",
    distance_m: float = 10_000.0,
    avg_hr: float | None = 145.0,
    max_hr: float | None = 175.0,
) -> dict:
    return {
        "id": id,
        "name": f"Run {id}",
        "type": "Run",
        "sport_type": sport_type,
        "start_date": f"{date}T06:00:00Z",
        "start_date_local": f"{date}T06:00:00Z",
        "distance_m": distance_m,
        "moving_time_s": 3000,
        "elapsed_time_s": 3100,
        "total_elevation_gain_m": 50.0,
        "average_speed_mps": 3.33,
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


class TestAggregateMonth:
    def test_basic_totals(self):
        activities = [
            _run(1, "2026-06-02"),
            _run(2, "2026-06-09"),
            _run(3, "2026-06-16"),
            _run(4, "2026-06-23"),
        ]
        stats = aggregate_month(activities, 2026, 6)
        assert stats.run_count == 4
        assert stats.total_distance_km == pytest.approx(40.0)

    def test_month_label(self):
        stats = aggregate_month([], 2026, 6)
        assert stats.month_label == "2026-06"
        assert stats.month_start == "2026-06-01"
        assert stats.month_end == "2026-06-30"

    def test_non_run_excluded(self):
        activities = [
            _run(1, "2026-06-02", sport_type="Run"),
            _run(2, "2026-06-03", sport_type="Badminton"),
            _run(3, "2026-06-04", sport_type="Walk"),
        ]
        stats = aggregate_month(activities, 2026, 6)
        assert stats.run_count == 1

    def test_best_run_is_longest(self):
        activities = [
            _run(1, "2026-06-02", distance_m=8_000),
            _run(2, "2026-06-09", distance_m=21_000),
            _run(3, "2026-06-16", distance_m=10_000),
        ]
        stats = aggregate_month(activities, 2026, 6)
        assert stats.best_run is not None
        assert stats.best_run.distance_km == pytest.approx(21.0)

    def test_hardest_run_is_highest_hr(self):
        activities = [
            _run(1, "2026-06-02", avg_hr=130.0),
            _run(2, "2026-06-09", avg_hr=165.0),
            _run(3, "2026-06-16", avg_hr=140.0),
        ]
        stats = aggregate_month(activities, 2026, 6)
        assert stats.hardest_run is not None
        assert stats.hardest_run.avg_hr == pytest.approx(165.0)

    def test_weeks_are_built(self):
        activities = [
            _run(1, "2026-06-02"),   # W23
            _run(2, "2026-06-09"),   # W24
            _run(3, "2026-06-16"),   # W25
        ]
        stats = aggregate_month(activities, 2026, 6)
        assert len(stats.weeks) == 3

    def test_empty_month(self):
        stats = aggregate_month([], 2026, 6)
        assert stats.run_count == 0
        assert stats.best_run is None
        assert stats.hardest_run is None
        assert stats.weeks == []

    def test_february_last_day(self):
        stats = aggregate_month([], 2026, 2)
        assert stats.month_end == "2026-02-28"

    def test_leap_year_february(self):
        stats = aggregate_month([], 2024, 2)
        assert stats.month_end == "2024-02-29"


class TestCheckMonthRisks:
    def test_volume_spike_flagged(self):
        activities = [_run(i, f"2026-06-{i*5:02d}") for i in range(1, 7)]
        stats = aggregate_month(activities, 2026, 6)
        # 60 km vs previous 40 km = +50% > 20% threshold
        check_month_risks(stats, previous_month_km=40.0, rolling_3m_km=None)
        assert any("jumped" in r for r in stats.risks)

    def test_no_flag_within_limit(self):
        activities = [_run(i, f"2026-06-{i*5:02d}") for i in range(1, 5)]
        stats = aggregate_month(activities, 2026, 6)
        # 40 km vs 38 km = +5% — under 20%
        check_month_risks(stats, previous_month_km=38.0, rolling_3m_km=None)
        assert not any("jumped" in r for r in stats.risks)

    def test_rolling_3m_spike(self):
        activities = [_run(i, f"2026-06-{i*5:02d}") for i in range(1, 7)]
        stats = aggregate_month(activities, 2026, 6)
        # 60 km vs 3m avg 30 km = +100% > 25%
        check_month_risks(stats, previous_month_km=None, rolling_3m_km=30.0)
        assert any("3-month" in r for r in stats.risks)

    def test_no_risks_clean_month(self):
        activities = [_run(i, f"2026-06-{i*5:02d}") for i in range(1, 5)]
        stats = aggregate_month(activities, 2026, 6)
        check_month_risks(stats, previous_month_km=38.0, rolling_3m_km=38.0)
        assert len(stats.risks) == 0


class TestRenderMonthlyReport:
    def _make_stats(self):
        activities = [
            _run(1, "2026-06-02", distance_m=10_000, avg_hr=130.0),
            _run(2, "2026-06-09", distance_m=21_000, avg_hr=145.0),
            _run(3, "2026-06-16", distance_m=10_000, avg_hr=160.0),
            _run(4, "2026-06-23", distance_m=8_000, avg_hr=135.0),
        ]
        stats = aggregate_month(activities, 2026, 6)
        check_month_risks(stats, previous_month_km=40.0, rolling_3m_km=None)
        return stats

    def test_contains_month_label(self):
        stats = self._make_stats()
        md = render_monthly_report(stats, None, None)
        assert "2026-06" in md

    def test_contains_all_sections(self):
        stats = self._make_stats()
        md = render_monthly_report(stats, None, None)
        assert "## 1. Summary" in md
        assert "## 2. Week-by-Week Breakdown" in md
        assert "## 3. Highlights" in md
        assert "## 4. Observations" in md
        assert "## 5. Risk Signals" in md
        assert "## 6. Notes for Codex / Claude" in md

    def test_total_distance_shown(self):
        stats = self._make_stats()
        md = render_monthly_report(stats, None, None)
        assert "49.0 km" in md

    def test_best_run_shown(self):
        stats = self._make_stats()
        md = render_monthly_report(stats, None, None)
        assert "Longest run" in md
        assert "21.0" in md or "21.00" in md

    def test_hardest_run_shown(self):
        stats = self._make_stats()
        md = render_monthly_report(stats, None, None)
        assert "Highest-effort run" in md

    def test_week_table_rows(self):
        stats = self._make_stats()
        md = render_monthly_report(stats, None, None)
        assert "W23" in md or "W24" in md or "W25" in md

    def test_previous_month_delta_shown(self):
        stats = self._make_stats()
        md = render_monthly_report(stats, previous_month_km=40.0, rolling_3m_km=None)
        assert "vs last month" in md

    def test_no_risk_clean_month(self):
        activities = [_run(i, f"2026-06-{i*5:02d}") for i in range(1, 5)]
        stats = aggregate_month(activities, 2026, 6)
        check_month_risks(stats, previous_month_km=38.0, rolling_3m_km=38.0)
        md = render_monthly_report(stats, 38.0, 38.0)
        assert "No month-level risk signals detected." in md


class TestMcpMonthlyToolRegistered:
    def test_generate_monthly_report_registered(self):
        from strava_training_ai.mcp_server import mcp
        names = {t.name for t in mcp._tool_manager.list_tools()}
        assert "generate_monthly_report" in names
