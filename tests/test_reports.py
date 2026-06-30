"""Tests for Markdown report rendering."""
from __future__ import annotations

from strava_training_ai.analysis import aggregate_week, check_risks, generate_recommendation
from strava_training_ai.reports import render_report


def _run(id: int = 1, distance_m: float = 10_000.0, avg_hr: float = 145.0) -> dict:
    return {
        "id": id,
        "name": f"Run {id}",
        "type": "Run",
        "sport_type": "Run",
        "start_date": "2026-06-23T06:00:00Z",
        "start_date_local": "2026-06-23T06:00:00Z",
        "distance_m": distance_m,
        "moving_time_s": 3000,
        "elapsed_time_s": 3100,
        "total_elevation_gain_m": 50.0,
        "average_speed_mps": 3.33,
        "max_speed_mps": 4.5,
        "average_heartrate": avg_hr,
        "max_heartrate": 175.0,
        "average_cadence": None,
        "average_watts": None,
        "kilojoules": None,
        "suffer_score": None,
        "perceived_exertion": None,
        "gear_id": None,
        "raw_json": "{}",
    }


class TestRenderReport:
    def _make_stats(self):
        # equal-distance runs so no long-run ratio flag fires (each is 33% of total)
        activities = [
            _run(id=1, distance_m=10_000, avg_hr=145.0),
            _run(id=2, distance_m=10_000, avg_hr=120.0),
            _run(id=3, distance_m=10_000, avg_hr=160.0),
        ]
        stats = aggregate_week(activities, "2026-06-23", "2026-06-29")
        check_risks(stats, None, None)
        return stats

    def test_contains_week_label(self):
        stats = self._make_stats()
        recs = generate_recommendation(stats, None)
        md = render_report("2026-W26", stats, None, None, recs)
        assert "2026-W26" in md

    def test_contains_distance(self):
        stats = self._make_stats()
        recs = generate_recommendation(stats, None)
        md = render_report("2026-W26", stats, None, None, recs)
        assert "30.0 km" in md

    def test_contains_sections(self):
        stats = self._make_stats()
        recs = generate_recommendation(stats, None)
        md = render_report("2026-W26", stats, None, None, recs)
        assert "## 1. Summary" in md
        assert "## 2. Runs This Week" in md
        assert "## 3. Training Load" in md
        assert "## 4. Observations" in md
        assert "## 5. Risk Signals" in md
        assert "## 6. Recommendation" in md
        assert "## 7. Notes for Codex / Claude" in md

    def test_run_table_row_present(self):
        stats = self._make_stats()
        recs = generate_recommendation(stats, None)
        md = render_report("2026-W26", stats, None, None, recs)
        assert "Run 1" in md or "Run 2" in md

    def test_no_risk_message(self):
        stats = self._make_stats()
        recs = generate_recommendation(stats, None)
        md = render_report("2026-W26", stats, None, None, recs)
        assert "No risk signals detected." in md

    def test_risk_shown_when_present(self):
        stats = self._make_stats()
        stats.risks = ["Distance jumped too fast."]
        recs = generate_recommendation(stats, None)
        md = render_report("2026-W26", stats, None, None, recs)
        assert "Distance jumped too fast." in md

    def test_previous_week_delta_shown(self):
        activities = [_run(id=1, distance_m=10_000)]
        prev = aggregate_week(activities, "2026-06-16", "2026-06-22")
        curr = aggregate_week(
            [_run(id=2, distance_m=12_000)], "2026-06-23", "2026-06-29"
        )
        recs = generate_recommendation(curr, prev)
        md = render_report("2026-W26", curr, prev, None, recs)
        assert "vs last week" in md
