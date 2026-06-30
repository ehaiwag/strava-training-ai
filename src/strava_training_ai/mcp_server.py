"""MCP server exposing Strava training tools to Claude / Codex."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from mcp.server.fastmcp import FastMCP

from strava_training_ai.analysis import (
    aggregate_week,
    analyze_race_streams,
    analyze_activity_streams,
    check_risks,
    compare_race_analyses,
    generate_recommendation,
    aggregate_month,
    check_month_risks,
)
from strava_training_ai.config import DB_PATH
from strava_training_ai.database import (
    activities_missing_streams,
    fetch_activity,
    fetch_activities_in_range,
    fetch_activities_since,
    fetch_month_history,
    fetch_similar_run_activities,
    fetch_streams,
    fetch_week_history,
    get_conn,
    init_db,
)
from strava_training_ai.reports import render_report, render_monthly_report
from strava_training_ai.sync import sync_activities, sync_streams

mcp = FastMCP("strava-training-ai")

# ── helpers ───────────────────────────────────────────────────────────────────

def _week_bounds_from_label(week_label: str) -> tuple[str, str]:
    """Return (start_iso, end_iso) for a 'YYYY-Www' label."""
    import re
    m = re.fullmatch(r"(\d{4})-W(\d{2})", week_label)
    if not m:
        raise ValueError(f"Week must be YYYY-Www, got: {week_label!r}")
    year, week = int(m.group(1)), int(m.group(2))
    monday = datetime.fromisocalendar(year, week, 1).replace(tzinfo=timezone.utc)
    sunday = monday + timedelta(days=6, hours=23, minutes=59, seconds=59)
    return monday.strftime("%Y-%m-%dT%H:%M:%SZ"), sunday.strftime("%Y-%m-%dT%H:%M:%SZ")


def _build_stats(start_iso: str, end_iso: str):
    init_db(DB_PATH)
    with get_conn(DB_PATH) as conn:
        activities = fetch_activities_in_range(conn, start_iso, end_iso)
        history = fetch_week_history(conn, start_iso, n_weeks=5)
        stream_metrics: dict[int, dict] = {}
        for a in activities:
            streams = fetch_streams(conn, a["id"])
            if streams:
                stream_metrics[a["id"]] = analyze_activity_streams(streams)

    current = aggregate_week(activities, start_iso[:10], end_iso[:10])
    previous = None
    if history and history[0]:
        pw_start = (datetime.fromisoformat(start_iso) - timedelta(days=7)).strftime("%Y-%m-%d")
        pw_end = (datetime.fromisoformat(start_iso) - timedelta(days=1)).strftime("%Y-%m-%d")
        previous = aggregate_week(history[0], pw_start, pw_end)
    rolling_4w_km: float | None = None
    valid = [aggregate_week(w, "", "").total_distance_km for w in history[1:5] if w]
    if valid:
        rolling_4w_km = sum(valid) / len(valid)
    check_risks(current, previous, rolling_4w_km)
    return current, previous, rolling_4w_km, stream_metrics


# ── tools ─────────────────────────────────────────────────────────────────────

@mcp.tool()
def sync_strava_data(days: int = 30) -> str:
    """Fetch recent activities from Strava and store them locally.

    Args:
        days: Number of days back to sync (default 30).
    """
    count = sync_activities(days=days)
    return f"Synced {count} activities from the last {days} days."


@mcp.tool()
def sync_strava_streams(days: int = 14, force: bool = False) -> str:
    """Fetch per-second stream data (HR, pace, cadence) for recent runs.

    Args:
        days: Number of days back to fetch streams for (default 14).
        force: Re-fetch even if streams already exist.
    """
    fetched, skipped = sync_streams(days=days, force=force)
    return f"Streams fetched: {fetched}, skipped: {skipped}."


@mcp.tool()
def get_recent_activities(days: int = 14) -> str:
    """Return recent activities as JSON.

    Args:
        days: Number of days to look back (default 14).
    """
    init_db(DB_PATH)
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    with get_conn(DB_PATH) as conn:
        rows = fetch_activities_since(conn, since)
    # return a trimmed summary to keep payload small
    summary = [
        {
            "id": r["id"],
            "date": (r["start_date_local"] or r["start_date"])[:10],
            "name": r["name"],
            "sport_type": r["sport_type"],
            "distance_km": round(r["distance_m"] / 1000, 2),
            "moving_time_s": r["moving_time_s"],
            "average_heartrate": r["average_heartrate"],
        }
        for r in rows
    ]
    return json.dumps(summary, indent=2)


@mcp.tool()
def get_activity_detail(activity_id: int) -> str:
    """Return full stored data for a single activity.

    Args:
        activity_id: Strava activity ID.
    """
    init_db(DB_PATH)
    with get_conn(DB_PATH) as conn:
        row = conn.execute(
            "SELECT * FROM activities WHERE id = ?", (activity_id,)
        ).fetchone()
    if not row:
        return json.dumps({"error": f"Activity {activity_id} not found."})
    return json.dumps(dict(row), indent=2)


@mcp.tool()
def get_activity_streams(
    activity_id: int,
    mode: str = "preview",
    every_n: int = 5,
) -> str:
    """Return stored stream data for an activity.

    Args:
        activity_id: Strava activity ID.
        mode: preview, full, or downsampled.
        every_n: Downsample interval when mode is downsampled.
    """
    init_db(DB_PATH)
    with get_conn(DB_PATH) as conn:
        streams = fetch_streams(conn, activity_id)
    if not streams:
        return json.dumps({
            "error": f"No streams for activity {activity_id}. "
                     "Run sync-streams first."
        })
    if mode == "full":
        return json.dumps(streams, indent=2)
    if mode == "downsampled":
        step = max(1, int(every_n))
        return json.dumps({
            k: {"length": len(v), "step": step, "data": v[::step]}
            for k, v in streams.items()
        }, indent=2)
    if mode != "preview":
        return json.dumps({"error": "mode must be preview, full, or downsampled"})
    return json.dumps({
        k: {"length": len(v), "sample": v[:5]}
        for k, v in streams.items()
    }, indent=2)


@mcp.tool()
def analyze_race_activity(
    activity_id: int,
    race_distance_m: float = 1609.344,
) -> str:
    """Analyse a race activity using stored streams.

    Args:
        activity_id: Strava activity ID.
        race_distance_m: Target race distance in metres; mile = 1609.344.
    """
    init_db(DB_PATH)
    with get_conn(DB_PATH) as conn:
        activity = fetch_activity(conn, activity_id)
        streams = fetch_streams(conn, activity_id)
    if not activity:
        return json.dumps({"error": f"Activity {activity_id} not found."})
    if not streams:
        return json.dumps({
            "error": f"No streams for activity {activity_id}. Run sync-streams first."
        })
    return json.dumps(analyze_race_streams(activity, streams, race_distance_m), indent=2)


@mcp.tool()
def compare_similar_races(
    activity_id: int,
    race_distance_m: float = 1609.344,
    distance_tolerance_m: float = 150.0,
    days: int = 365,
) -> str:
    """Compare an activity against similar-distance run races.

    Args:
        activity_id: Reference Strava activity ID.
        race_distance_m: Target race distance in metres; mile = 1609.344.
        distance_tolerance_m: Distance window around race_distance_m.
        days: Number of days back from the reference race to search.
    """
    init_db(DB_PATH)
    with get_conn(DB_PATH) as conn:
        activity = fetch_activity(conn, activity_id)
        if not activity:
            return json.dumps({"error": f"Activity {activity_id} not found."})
        start_dt = datetime.fromisoformat(
            activity["start_date"].replace("Z", "+00:00")
        ) - timedelta(days=days)
        start_iso = start_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        end_iso = activity["start_date"]
        races = fetch_similar_run_activities(
            conn, race_distance_m, start_iso, end_iso, distance_tolerance_m
        )
        analyses = []
        reference_analysis = None
        for race in races:
            streams = fetch_streams(conn, race["id"])
            if streams:
                analysis = analyze_race_streams(race, streams, race_distance_m)
                if race["id"] == activity_id:
                    reference_analysis = analysis
                analyses.append(analysis)
    if reference_analysis and reference_analysis.get("race_time_s"):
        max_time_s = float(reference_analysis["race_time_s"]) * 1.5
        analyses = [
            a for a in analyses
            if a.get("race_time_s") is not None and float(a["race_time_s"]) <= max_time_s
        ]
    return json.dumps(compare_race_analyses(analyses), indent=2)


@mcp.tool()
def get_pre_race_context(activity_id: int, weeks: int = 6) -> str:
    """Return training context before a race.

    Args:
        activity_id: Strava activity ID.
        weeks: Number of weeks before race day to summarize.
    """
    init_db(DB_PATH)
    with get_conn(DB_PATH) as conn:
        activity = fetch_activity(conn, activity_id)
        if not activity:
            return json.dumps({"error": f"Activity {activity_id} not found."})
        race_dt = datetime.fromisoformat(activity["start_date"].replace("Z", "+00:00"))
        start_dt = race_dt - timedelta(days=7 * weeks)
        end_dt = race_dt - timedelta(seconds=1)
        rows = fetch_activities_in_range(
            conn,
            start_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            end_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        )

    weekly = []
    for i in range(weeks, 0, -1):
        wk_start = race_dt - timedelta(days=7 * i)
        wk_end = race_dt - timedelta(days=7 * (i - 1), seconds=1)
        wk_rows = [
            r
            for r in rows
            if wk_start
            <= datetime.fromisoformat(r["start_date"].replace("Z", "+00:00"))
            <= wk_end
        ]
        stats = aggregate_week(
            wk_rows,
            wk_start.strftime("%Y-%m-%d"),
            wk_end.strftime("%Y-%m-%d"),
        )
        weekly.append({
            "label": f"week_minus_{i}",
            "start": stats.week_start,
            "end": stats.week_end,
            "run_count": stats.run_count,
            "distance_km": round(stats.total_distance_km, 2),
            "hard_run_count": stats.hard_run_count,
            "long_run_km": (
                round(stats.long_run.distance_km, 2) if stats.long_run else None
            ),
        })

    runs = aggregate_week(
        rows,
        start_dt.strftime("%Y-%m-%d"),
        end_dt.strftime("%Y-%m-%d"),
    )
    last7_start = race_dt - timedelta(days=7)
    last7_rows = [
        r
        for r in rows
        if last7_start
        <= datetime.fromisoformat(r["start_date"].replace("Z", "+00:00"))
        <= end_dt
    ]
    last7 = aggregate_week(
        last7_rows,
        last7_start.strftime("%Y-%m-%d"),
        end_dt.strftime("%Y-%m-%d"),
    )
    return json.dumps({
        "activity_id": activity_id,
        "race_date": activity["start_date_local"][:10] or activity["start_date"][:10],
        "weeks": weeks,
        "total_distance_km": round(runs.total_distance_km, 2),
        "average_weekly_km": (
            round(runs.total_distance_km / weeks, 2) if weeks else None
        ),
        "run_count": runs.run_count,
        "hard_run_count": runs.hard_run_count,
        "long_run_km": round(runs.long_run.distance_km, 2) if runs.long_run else None,
        "last_7_days_km": round(last7.total_distance_km, 2),
        "last_7_days_runs": last7.run_count,
        "weekly_breakdown": weekly,
    }, indent=2)


@mcp.tool()
def get_weekly_summary(start_date: str, end_date: str) -> str:
    """Return a structured weekly summary from cached data as JSON.

    Args:
        start_date: Week start in YYYY-MM-DD format.
        end_date: Week end in YYYY-MM-DD format.
    """
    start_iso = f"{start_date}T00:00:00Z"
    end_iso = f"{end_date}T23:59:59Z"
    current, previous, rolling_4w_km, stream_metrics = _build_stats(start_iso, end_iso)
    recs = generate_recommendation(current, previous)

    result: dict[str, Any] = {
        "week_start": current.week_start,
        "week_end": current.week_end,
        "total_distance_km": round(current.total_distance_km, 2),
        "total_moving_time_s": current.total_moving_time_s,
        "run_count": current.run_count,
        "hard_run_count": current.hard_run_count,
        "easy_run_count": current.easy_run_count,
        "total_elevation_m": round(current.total_elevation_m, 1),
        "average_hr": round(current.average_hr, 1) if current.average_hr else None,
        "max_hr": current.max_hr,
        "long_run_km": round(current.long_run.distance_km, 2) if current.long_run else None,
        "previous_week_km": round(previous.total_distance_km, 2) if previous else None,
        "rolling_4w_avg_km": round(rolling_4w_km, 2) if rolling_4w_km else None,
        "risks": current.risks,
        "observations": current.observations,
        "recommendations": recs,
        "stream_data_available": len(stream_metrics),
    }
    return json.dumps(result, indent=2)


@mcp.tool()
def analyze_training_week(start_date: str, end_date: str) -> str:
    """Analyse a training week and return risks, observations, and recommendations.

    Args:
        start_date: Week start in YYYY-MM-DD format.
        end_date: Week end in YYYY-MM-DD format.
    """
    return get_weekly_summary(start_date, end_date)


@mcp.tool()
def generate_weekly_report(start_date: str, end_date: str) -> str:
    """Generate a full Markdown weekly training report.

    Args:
        start_date: Week start in YYYY-MM-DD format.
        end_date: Week end in YYYY-MM-DD format.
    """
    # derive a week label from the start date
    dt = datetime.fromisoformat(start_date)
    year, week, _ = dt.isocalendar()
    week_label = f"{year}-W{week:02d}"

    start_iso = f"{start_date}T00:00:00Z"
    end_iso = f"{end_date}T23:59:59Z"
    current, previous, rolling_4w_km, stream_metrics = _build_stats(start_iso, end_iso)
    recs = generate_recommendation(current, previous)
    return render_report(week_label, current, previous, rolling_4w_km, recs, stream_metrics)


@mcp.tool()
def generate_monthly_report(month: str) -> str:
    """Generate a full Markdown monthly training report.

    Args:
        month: Calendar month in YYYY-MM format, e.g. '2026-06'.
    """
    import calendar as _cal
    import re

    m = re.fullmatch(r"(\d{4})-(\d{2})", month)
    if not m:
        return json.dumps({"error": "month must be YYYY-MM format"})
    year, mon = int(m.group(1)), int(m.group(2))
    if not 1 <= mon <= 12:
        return json.dumps({"error": "month must be between 01 and 12"})

    _, last_day = _cal.monthrange(year, mon)
    start_iso = f"{year}-{mon:02d}-01T00:00:00Z"
    end_iso = f"{year}-{mon:02d}-{last_day:02d}T23:59:59Z"

    init_db(DB_PATH)
    with get_conn(DB_PATH) as conn:
        activities = fetch_activities_in_range(conn, start_iso, end_iso)
        history = fetch_month_history(conn, year, mon, n_months=4)
        stream_metrics: dict[int, dict] = {}
        for a in activities:
            streams = fetch_streams(conn, a["id"])
            if streams:
                stream_metrics[a["id"]] = analyze_activity_streams(streams)

    stats = aggregate_month(activities, year, mon)

    previous_month_km: float | None = None
    if history and history[0]:
        prev = aggregate_month(history[0], year, mon)
        previous_month_km = prev.total_distance_km

    rolling_3m_km: float | None = None
    valid = [aggregate_month(h, year, mon).total_distance_km for h in history[1:4] if h]
    if valid:
        rolling_3m_km = sum(valid) / len(valid)

    check_month_risks(stats, previous_month_km, rolling_3m_km)
    return render_monthly_report(stats, previous_month_km, rolling_3m_km, stream_metrics)


# ── entry point ───────────────────────────────────────────────────────────────

def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
