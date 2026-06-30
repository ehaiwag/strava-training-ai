"""Markdown weekly and monthly report generation."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from strava_training_ai.analysis import (
    MonthlyStats,
    WeeklyStats,
    format_duration,
    format_pace,
)
from strava_training_ai.config import REPORTS_DIR


def _hr_str(hr: float | None) -> str:
    return f"{hr:.0f} bpm" if hr else "—"


def _pace_str(pace_s: float | None) -> str:
    return format_pace(pace_s) if pace_s else "—"


def render_report(
    week_label: str,
    current: WeeklyStats,
    previous: WeeklyStats | None,
    rolling_4w_km: float | None,
    recommendations: list[str],
    stream_metrics: dict[int, dict[str, Any]] | None = None,
) -> str:
    stream_metrics = stream_metrics or {}
    lines: list[str] = []
    a = lines.append

    a(f"# Weekly Training Report: {week_label}")
    a("")
    a(f"**Period:** {current.week_start} → {current.week_end}")
    a("")

    # ── 1. Summary ───────────────────────────────────────────────────────────
    a("## 1. Summary")
    a("")
    a(f"- **Total distance:** {current.total_distance_km:.1f} km")
    a(f"- **Total moving time:** {format_duration(current.total_moving_time_s)}")
    a(f"- **Runs:** {current.run_count}")
    long_km = f"{current.long_run.distance_km:.1f} km" if current.long_run else "—"
    a(f"- **Longest run:** {long_km}")
    a(f"- **Hard sessions:** {current.hard_run_count}")
    a(f"- **Easy runs:** {current.easy_run_count}")
    a(f"- **Elevation gain:** {current.total_elevation_m:.0f} m")
    a(f"- **Average HR:** {_hr_str(current.average_hr)}")
    a(f"- **Peak HR:** {_hr_str(current.max_hr)}")
    drift_count = sum(1 for m in stream_metrics.values() if m.get("hr_drift_flag"))
    if stream_metrics:
        a(f"- **Cardiac drift flags:** {drift_count} of {len(stream_metrics)} runs with streams")
    a("")

    # ── 2. Run detail ─────────────────────────────────────────────────────────
    if current.runs:
        a("## 2. Runs This Week")
        a("")
        has_streams = bool(stream_metrics)
        header = "| Date | Name | Dist (km) | Time | Pace /km | Avg HR | Effort |"
        sep    = "|---|---|---:|---:|---:|---:|---|"
        if has_streams:
            header += " HR Drift |"
            sep    += "---:|"
        a(header)
        a(sep)
        for r in sorted(current.runs, key=lambda x: x.date):
            row = (
                f"| {r.date} | {r.name} | {r.distance_km:.2f} "
                f"| {format_duration(r.moving_time_s)} "
                f"| {_pace_str(r.pace_s_per_km)} "
                f"| {_hr_str(r.avg_hr)} "
                f"| {r.effort} |"
            )
            if has_streams:
                sm = stream_metrics.get(r.activity_id, {})
                drift = sm.get("hr_drift")
                if drift is not None:
                    flag = " ⚠️" if sm.get("hr_drift_flag") else ""
                    row += f" {drift*100:+.1f}%{flag} |"
                else:
                    row += " — |"
            a(row)
        a("")

    # ── 3. Training load ──────────────────────────────────────────────────────
    a("## 3. Training Load")
    a("")
    if previous and previous.total_distance_km > 0:
        delta = current.total_distance_km - previous.total_distance_km
        pct = delta / previous.total_distance_km * 100
        sign = "+" if delta >= 0 else ""
        a(f"- **vs last week:** {sign}{delta:.1f} km ({sign}{pct:.0f}%)")
    else:
        a("- **vs last week:** no prior week data")
    if rolling_4w_km:
        delta4 = current.total_distance_km - rolling_4w_km
        pct4 = delta4 / rolling_4w_km * 100
        sign4 = "+" if delta4 >= 0 else ""
        a(f"- **vs 4-week avg ({rolling_4w_km:.1f} km):** {sign4}{delta4:.1f} km ({sign4}{pct4:.0f}%)")
    else:
        a("- **vs 4-week avg:** not enough history")
    a("")

    # ── 4. Observations ───────────────────────────────────────────────────────
    a("## 4. Observations")
    a("")
    if current.observations:
        for obs in current.observations:
            a(f"- {obs}")
    else:
        a("- No notable observations.")
    a("")

    # ── 5. Risk Signals ───────────────────────────────────────────────────────
    a("## 5. Risk Signals")
    a("")
    if current.risks:
        for risk in current.risks:
            a(f"- ⚠️  {risk}")
    else:
        a("- No risk signals detected.")
    # add stream-derived drift warnings
    for run in current.runs:
        sm = stream_metrics.get(run.activity_id, {})
        if sm.get("hr_drift_flag"):
            drift_pct = sm["hr_drift"] * 100
            a(f"- ⚠️  {run.name} ({run.date}): cardiac drift {drift_pct:+.1f}% — "
              "HR rose significantly over the second half at similar pace.")
    a("")

    # ── 6. Recommendation ─────────────────────────────────────────────────────
    a("## 6. Recommendation for Next Week")
    a("")
    for rec in recommendations:
        a(f"- {rec}")
    a("")

    # ── 7. Notes for Codex / Claude ───────────────────────────────────────────
    a("## 7. Notes for Codex / Claude")
    a("")
    a(f"- Week: {week_label}")
    a(f"- Run count: {current.run_count}")
    a(f"- Total km: {current.total_distance_km:.1f}")
    a(f"- Hard sessions: {current.hard_run_count}")
    a(f"- Risk flags: {len(current.risks)}")
    a(f"- Stream data available: {len(stream_metrics)} of {current.run_count} runs")
    if current.long_run:
        a(f"- Longest run: {current.long_run.distance_km:.1f} km on {current.long_run.date}")
    a("")
    a("*Generated by strava-training-ai. Sync with `strava-ai sync` to refresh data.*")

    return "\n".join(lines)


def save_report(label: str, content: str) -> Path:
    """Write report to ~/.strava-ai/reports/<label>.md and return the path."""
    path = REPORTS_DIR / f"{label}.md"
    path.write_text(content, encoding="utf-8")
    return path


# ── monthly report ────────────────────────────────────────────────────────────

import calendar as _calendar


def render_monthly_report(
    stats: MonthlyStats,
    previous_month_km: float | None,
    rolling_3m_km: float | None,
    stream_metrics: dict[int, dict[str, Any]] | None = None,
) -> str:
    stream_metrics = stream_metrics or {}
    lines: list[str] = []
    a = lines.append

    month_name = _calendar.month_name[stats.month]
    a(f"# Monthly Training Report: {stats.month_label}")
    a("")
    a(f"**Period:** {stats.month_start} → {stats.month_end} ({month_name} {stats.year})")
    a("")

    # ── 1. Summary ────────────────────────────────────────────────────────────
    a("## 1. Summary")
    a("")
    a(f"- **Total distance:** {stats.total_distance_km:.1f} km")
    a(f"- **Total moving time:** {format_duration(stats.total_moving_time_s)}")
    a(f"- **Total runs:** {stats.run_count}")
    a(f"- **Hard sessions:** {stats.hard_run_count}")
    a(f"- **Easy runs:** {stats.easy_run_count}")
    a(f"- **Elevation gain:** {stats.total_elevation_m:.0f} m")
    a(f"- **Average HR:** {_hr_str(stats.average_hr)}")
    a(f"- **Peak HR:** {_hr_str(stats.max_hr)}")
    if previous_month_km:
        delta = stats.total_distance_km - previous_month_km
        pct = delta / previous_month_km * 100
        sign = "+" if delta >= 0 else ""
        a(f"- **vs last month:** {sign}{delta:.1f} km ({sign}{pct:.0f}%)")
    if rolling_3m_km:
        delta3 = stats.total_distance_km - rolling_3m_km
        pct3 = delta3 / rolling_3m_km * 100
        sign3 = "+" if delta3 >= 0 else ""
        a(f"- **vs 3-month avg ({rolling_3m_km:.0f} km):** {sign3}{delta3:.1f} km ({sign3}{pct3:.0f}%)")
    a("")

    # ── 2. Week-by-week breakdown ─────────────────────────────────────────────
    a("## 2. Week-by-Week Breakdown")
    a("")
    a("| Week | Dates | Runs | Distance (km) | Hard | Easy | Elevation (m) | Avg HR |")
    a("|---|---|---:|---:|---:|---:|---:|---:|")
    for w in stats.weeks:
        iso_year, iso_week, _ = _calendar.datetime.datetime.fromisoformat(
            w.week_start
        ).isocalendar()
        week_label = f"{iso_year}-W{iso_week:02d}"
        a(
            f"| {week_label} | {w.week_start} → {w.week_end} "
            f"| {w.run_count} "
            f"| {w.total_distance_km:.1f} "
            f"| {w.hard_run_count} "
            f"| {w.easy_run_count} "
            f"| {w.total_elevation_m:.0f} "
            f"| {_hr_str(w.average_hr)} |"
        )
    a("")

    # ── 3. Highlights ─────────────────────────────────────────────────────────
    a("## 3. Highlights")
    a("")
    if stats.best_run:
        r = stats.best_run
        a(f"**Longest run:** {r.name} on {r.date}")
        a(f"- Distance: {r.distance_km:.2f} km")
        a(f"- Time: {format_duration(r.moving_time_s)}")
        a(f"- Pace: {_pace_str(r.pace_s_per_km)} /km")
        a(f"- Avg HR: {_hr_str(r.avg_hr)}")
        sm = stream_metrics.get(r.activity_id, {})
        if sm.get("hr_drift") is not None:
            flag = " ⚠️" if sm["hr_drift_flag"] else ""
            a(f"- HR drift: {sm['hr_drift']*100:+.1f}%{flag}")
    else:
        a("- No long run data available.")
    a("")
    if stats.hardest_run and stats.hardest_run is not stats.best_run:
        r = stats.hardest_run
        a(f"**Highest-effort run:** {r.name} on {r.date}")
        a(f"- Distance: {r.distance_km:.2f} km")
        a(f"- Avg HR: {_hr_str(r.avg_hr)} (effort: {r.effort})")
        a(f"- Pace: {_pace_str(r.pace_s_per_km)} /km")
    elif stats.hardest_run:
        a("*(Longest run and highest-effort run are the same.)*")
    a("")

    # ── 4. Observations ───────────────────────────────────────────────────────
    a("## 4. Observations")
    a("")
    if stats.observations:
        for obs in stats.observations:
            a(f"- {obs}")
    else:
        a("- No notable observations.")
    a("")

    # ── 5. Risk Signals ───────────────────────────────────────────────────────
    a("## 5. Risk Signals")
    a("")
    if stats.risks:
        for risk in stats.risks:
            a(f"- ⚠️  {risk}")
    else:
        a("- No month-level risk signals detected.")
    a("")

    # ── 6. Notes for Codex / Claude ───────────────────────────────────────────
    a("## 6. Notes for Codex / Claude")
    a("")
    a(f"- Month: {stats.month_label}")
    a(f"- Total runs: {stats.run_count}")
    a(f"- Total km: {stats.total_distance_km:.1f}")
    a(f"- Hard sessions: {stats.hard_run_count}")
    a(f"- Weeks in report: {len(stats.weeks)}")
    a(f"- Month-level risk flags: {len(stats.risks)}")
    if stats.best_run:
        a(f"- Longest run: {stats.best_run.distance_km:.1f} km on {stats.best_run.date}")
    if stats.hardest_run:
        a(f"- Highest-HR run: {_hr_str(stats.hardest_run.avg_hr)} on {stats.hardest_run.date}")
    a("")
    a("*Generated by strava-training-ai. Sync with `strava-ai sync` to refresh data.*")

    return "\n".join(lines)
