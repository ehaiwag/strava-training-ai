"""Training analysis logic: classification, weekly aggregation, risk heuristics."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

# ── constants ─────────────────────────────────────────────────────────────────

# sport_types treated as runs for weekly run analysis
RUN_SPORT_TYPES = {"Run", "TrailRun", "VirtualRun", "Treadmill"}

# HR thresholds for effort classification (% of observed session max HR)
# Uses per-session max HR so it works without a configured max HR
EASY_HR_RATIO = 0.76
HARD_HR_RATIO = 0.88

# minimum distance to count as a meaningful run (filters out warm-up segments)
MIN_RUN_DISTANCE_M = 1_000

# risk thresholds from PLANNING.md
WEEKLY_DISTANCE_INCREASE_LIMIT = 1.15   # 15% week-over-week
LONG_RUN_VOLUME_RATIO_LIMIT    = 0.35   # long run ≤ 35% of weekly volume
MAX_HARD_RUNS_PER_WEEK         = 3
HARD_SESSION_GAP_HOURS         = 48     # flag if two hard runs within 48 h


# ── run classification ────────────────────────────────────────────────────────

def classify_run(avg_hr: float | None, max_hr: float | None) -> str:
    """Return 'hard', 'easy', 'moderate', or 'unknown' for a single run."""
    if avg_hr is None or max_hr is None or max_hr <= 0:
        return "unknown"
    ratio = avg_hr / max_hr
    if ratio >= HARD_HR_RATIO:
        return "hard"
    if ratio <= EASY_HR_RATIO:
        return "easy"
    return "moderate"


def pace_per_km(distance_m: float, moving_time_s: int) -> float | None:
    """Seconds per km, or None if distance is negligible."""
    if distance_m < 100:
        return None
    return (moving_time_s / distance_m) * 1000


def format_pace(pace_s_per_km: float) -> str:
    mins, secs = divmod(int(pace_s_per_km), 60)
    return f"{mins}:{secs:02d}"


def format_duration(total_seconds: int) -> str:
    h, rem = divmod(total_seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}h {m:02d}m"
    return f"{m}m {s:02d}s"


# ── weekly aggregation ────────────────────────────────────────────────────────

@dataclass
class RunDetail:
    activity_id: int
    date: str          # YYYY-MM-DD
    name: str
    sport_type: str
    distance_km: float
    moving_time_s: int
    elevation_m: float
    avg_hr: float | None
    max_hr: float | None
    effort: str        # hard / easy / moderate / unknown
    pace_s_per_km: float | None


@dataclass
class WeeklyStats:
    week_start: str    # YYYY-MM-DD (Monday)
    week_end: str      # YYYY-MM-DD (Sunday)
    runs: list[RunDetail] = field(default_factory=list)

    # computed from runs
    total_distance_km: float = 0.0
    total_moving_time_s: int = 0
    total_elevation_m: float = 0.0
    run_count: int = 0
    hard_run_count: int = 0
    easy_run_count: int = 0
    long_run: RunDetail | None = None
    average_hr: float | None = None
    max_hr: float | None = None

    # risk flags (populated by check_risks)
    risks: list[str] = field(default_factory=list)
    observations: list[str] = field(default_factory=list)


def _parse_date(iso: str) -> datetime:
    """Parse an ISO 8601 datetime string to a timezone-aware datetime."""
    iso = iso.strip()
    # handle both 'Z' suffix and '+HH:MM' offset
    if iso.endswith("Z"):
        iso = iso[:-1] + "+00:00"
    return datetime.fromisoformat(iso)


def week_bounds(year: int, week: int) -> tuple[datetime, datetime]:
    """Return (monday, sunday) for an ISO week as timezone-aware UTC datetimes."""
    monday = datetime.fromisocalendar(year, week, 1).replace(tzinfo=timezone.utc)
    sunday = monday + timedelta(days=6, hours=23, minutes=59, seconds=59)
    return monday, sunday


def aggregate_week(
    activities: list[dict[str, Any]],
    week_start_date: str,
    week_end_date: str,
) -> WeeklyStats:
    """Build a WeeklyStats from a list of DB activity dicts."""
    stats = WeeklyStats(week_start=week_start_date, week_end=week_end_date)

    hr_values: list[float] = []
    max_hr_values: list[float] = []

    for a in activities:
        sport = a.get("sport_type") or a.get("type", "")
        if sport not in RUN_SPORT_TYPES:
            continue
        dist_m = a.get("distance_m", 0.0) or 0.0
        if dist_m < MIN_RUN_DISTANCE_M:
            continue

        dist_km = dist_m / 1000
        moving_s = a.get("moving_time_s", 0) or 0
        elev = a.get("total_elevation_gain_m", 0.0) or 0.0
        avg_hr = a.get("average_heartrate")
        max_hr = a.get("max_heartrate")
        effort = classify_run(avg_hr, max_hr)
        p = pace_per_km(dist_m, moving_s)

        date_str = (a.get("start_date_local") or a.get("start_date", ""))[:10]

        run = RunDetail(
            activity_id=a["id"],
            date=date_str,
            name=a.get("name", ""),
            sport_type=sport,
            distance_km=dist_km,
            moving_time_s=moving_s,
            elevation_m=elev,
            avg_hr=avg_hr,
            max_hr=max_hr,
            effort=effort,
            pace_s_per_km=p,
        )
        stats.runs.append(run)

        stats.total_distance_km += dist_km
        stats.total_moving_time_s += moving_s
        stats.total_elevation_m += elev
        stats.run_count += 1

        if effort == "hard":
            stats.hard_run_count += 1
        elif effort == "easy":
            stats.easy_run_count += 1

        if avg_hr:
            hr_values.append(avg_hr)
        if max_hr:
            max_hr_values.append(max_hr)

    if stats.runs:
        stats.long_run = max(stats.runs, key=lambda r: r.distance_km)

    if hr_values:
        stats.average_hr = sum(hr_values) / len(hr_values)
    if max_hr_values:
        stats.max_hr = max(max_hr_values)

    return stats


# ── risk heuristics ───────────────────────────────────────────────────────────

def check_risks(
    current: WeeklyStats,
    previous: WeeklyStats | None,
    rolling_4w_km: float | None,
) -> WeeklyStats:
    """Populate current.risks and current.observations in-place. Returns current."""
    risks = current.risks
    obs = current.observations

    # distance increase vs previous week
    if previous and previous.total_distance_km > 0:
        ratio = current.total_distance_km / previous.total_distance_km
        change_pct = (ratio - 1) * 100
        if ratio > WEEKLY_DISTANCE_INCREASE_LIMIT:
            risks.append(
                f"Weekly distance jumped {change_pct:+.0f}% vs last week "
                f"({previous.total_distance_km:.1f} → {current.total_distance_km:.1f} km). "
                f"Limit is +15%."
            )
        elif ratio < 0.7:
            obs.append(
                f"Weekly distance dropped {abs(change_pct):.0f}% vs last week — "
                "planned recovery or missed sessions."
            )
        else:
            obs.append(
                f"Weekly distance changed {change_pct:+.0f}% vs last week "
                f"({previous.total_distance_km:.1f} → {current.total_distance_km:.1f} km)."
            )

    # distance vs 4-week rolling average
    if rolling_4w_km and rolling_4w_km > 0:
        ratio_4w = current.total_distance_km / rolling_4w_km
        if ratio_4w > 1.20:
            risks.append(
                f"Weekly distance {current.total_distance_km:.1f} km is "
                f"{(ratio_4w-1)*100:.0f}% above 4-week average ({rolling_4w_km:.1f} km)."
            )
        else:
            obs.append(
                f"4-week average: {rolling_4w_km:.1f} km/week. "
                f"This week is {(ratio_4w-1)*100:+.0f}% relative to that."
            )

    # long run proportion
    if current.long_run and current.total_distance_km > 0:
        lr_ratio = current.long_run.distance_km / current.total_distance_km
        if lr_ratio > LONG_RUN_VOLUME_RATIO_LIMIT:
            risks.append(
                f"Long run ({current.long_run.distance_km:.1f} km) is "
                f"{lr_ratio*100:.0f}% of weekly volume — above 35% guideline."
            )

    # too many hard sessions
    if current.hard_run_count >= MAX_HARD_RUNS_PER_WEEK:
        risks.append(
            f"{current.hard_run_count} hard runs this week. "
            "More than 2 hard sessions per week increases injury risk."
        )

    # hard sessions too close together
    hard_runs = sorted(
        [r for r in current.runs if r.effort == "hard"],
        key=lambda r: r.date,
    )
    for i in range(1, len(hard_runs)):
        prev_date = datetime.fromisoformat(hard_runs[i - 1].date)
        curr_date = datetime.fromisoformat(hard_runs[i].date)
        gap_hours = (curr_date - prev_date).total_seconds() / 3600
        if gap_hours < HARD_SESSION_GAP_HOURS:
            risks.append(
                f"Hard runs on {hard_runs[i-1].date} and {hard_runs[i].date} "
                f"are only {gap_hours:.0f}h apart — less than 48h recovery."
            )

    # no easy runs
    if current.run_count >= 3 and current.easy_run_count == 0:
        risks.append(
            "No easy runs detected. At least one easy/recovery run per week is recommended."
        )

    return current


# ── recommendation generator ──────────────────────────────────────────────────

def generate_recommendation(
    current: WeeklyStats,
    previous: WeeklyStats | None,
) -> list[str]:
    """Return a short list of plain-language recommendations."""
    recs: list[str] = []

    if not current.risks:
        # good week — suggest modest progression
        if previous and previous.total_distance_km > 0:
            next_km = round(current.total_distance_km * 1.05, 1)
            recs.append(
                f"Week looks solid. You can aim for ~{next_km} km next week "
                "(a conservative 5% step-up)."
            )
        else:
            recs.append("Training load looks reasonable. Maintain similar volume next week.")
    else:
        recs.append("Address the risk signals above before adding more volume or intensity.")

    if current.hard_run_count >= 2:
        recs.append(
            "Limit next week to 1–2 hard sessions maximum. "
            "Fill remaining days with easy runs or rest."
        )
    elif current.hard_run_count == 0 and current.run_count >= 3:
        recs.append(
            "Consider adding one quality session next week "
            "(tempo or intervals) if you feel fresh."
        )

    if current.long_run and current.long_run.distance_km > 0:
        if current.long_run.distance_km / max(current.total_distance_km, 1) > 0.30:
            recs.append(
                "Keep next long run similar length or slightly shorter "
                "to consolidate the training stimulus."
            )

    return recs


# ── stream-based analysis ─────────────────────────────────────────────────────

HR_DRIFT_THRESHOLD = 0.08   # flag if HR rises >8% over second half vs first half at similar pace


def compute_hr_drift(
    heartrate: list[float],
    time_s: list[int],
) -> float | None:
    """Return HR drift ratio: avg(second half HR) / avg(first half HR) - 1.

    Positive value means HR rose over the run (cardiac drift).
    Returns None if data is too short.
    """
    n = len(heartrate)
    if n < 20 or len(time_s) < 20:
        return None
    mid = n // 2
    first_avg = sum(heartrate[:mid]) / mid
    second_avg = sum(heartrate[mid:]) / (n - mid)
    if first_avg <= 0:
        return None
    return (second_avg - first_avg) / first_avg


def compute_pace_hr_ratio(
    distance: list[float],
    heartrate: list[float],
    time_s: list[int],
    window: int = 60,
) -> float | None:
    """Return the median pace-to-HR ratio over `window`-second buckets.

    A rising ratio (HR increasing relative to pace) signals accumulating
    fatigue. Returns None if data is insufficient.
    """
    if len(distance) < window or len(heartrate) < window:
        return None

    ratios: list[float] = []
    for i in range(0, len(time_s) - window, window):
        d = distance[i + window] - distance[i]
        t = time_s[i + window] - time_s[i]
        hr_avg = sum(heartrate[i:i + window]) / window
        if d > 10 and t > 0 and hr_avg > 0:
            pace_s_per_m = t / d
            ratios.append(pace_s_per_m * hr_avg)

    if not ratios:
        return None
    ratios.sort()
    mid = len(ratios) // 2
    return ratios[mid]  # median


def analyze_activity_streams(streams: dict[str, list]) -> dict:
    """Return a dict of stream-derived metrics for a single activity.

    Safe to call with partial or empty streams — missing keys return None.
    """
    hr = streams.get("heartrate", [])
    t = streams.get("time", [])
    dist = streams.get("distance", [])

    result: dict = {}
    result["hr_drift"] = compute_hr_drift(hr, t)
    result["hr_drift_flag"] = (
        result["hr_drift"] is not None
        and result["hr_drift"] > HR_DRIFT_THRESHOLD
    )
    result["pace_hr_ratio"] = compute_pace_hr_ratio(dist, hr, t)
    result["has_streams"] = bool(hr)
    result["data_points"] = len(hr)

    if hr:
        result["stream_avg_hr"] = sum(hr) / len(hr)
        result["stream_max_hr"] = max(hr)
    else:
        result["stream_avg_hr"] = None
        result["stream_max_hr"] = None

    return result


# ── monthly aggregation ───────────────────────────────────────────────────────

import calendar as _calendar


@dataclass
class MonthlyStats:
    year: int
    month: int                         # 1-12
    month_label: str                   # "2026-06"
    month_start: str                   # "2026-06-01"
    month_end: str                     # "2026-06-30"

    # totals
    total_distance_km: float = 0.0
    total_moving_time_s: int = 0
    total_elevation_m: float = 0.0
    run_count: int = 0
    hard_run_count: int = 0
    easy_run_count: int = 0
    average_hr: float | None = None
    max_hr: float | None = None

    # highlights
    best_run: RunDetail | None = None       # longest distance
    hardest_run: RunDetail | None = None    # highest avg HR

    # per-week breakdown (ordered Monday-first within the month)
    weeks: list[WeeklyStats] = field(default_factory=list)

    # month-level risk signals and observations
    risks: list[str] = field(default_factory=list)
    observations: list[str] = field(default_factory=list)


def aggregate_month(
    activities: list[dict[str, Any]],
    year: int,
    month: int,
) -> MonthlyStats:
    """Build a MonthlyStats from a flat list of DB activity dicts."""
    _, last_day = _calendar.monthrange(year, month)
    month_start = f"{year}-{month:02d}-01"
    month_end = f"{year}-{month:02d}-{last_day:02d}"
    month_label = f"{year}-{month:02d}"

    stats = MonthlyStats(
        year=year,
        month=month,
        month_label=month_label,
        month_start=month_start,
        month_end=month_end,
    )

    # split activities into ISO-week buckets that overlap with this month
    week_buckets: dict[tuple[int, int], list[dict]] = {}
    for a in activities:
        sport = a.get("sport_type") or a.get("type", "")
        if sport not in RUN_SPORT_TYPES:
            continue
        if (a.get("distance_m") or 0) < MIN_RUN_DISTANCE_M:
            continue
        date_str = (a.get("start_date_local") or a.get("start_date", ""))[:10]
        try:
            dt = datetime.fromisoformat(date_str)
        except ValueError:
            continue
        iso_year, iso_week, _ = dt.isocalendar()
        key = (iso_year, iso_week)
        week_buckets.setdefault(key, []).append(a)

    # aggregate each week
    hr_values: list[float] = []
    max_hr_values: list[float] = []

    for (iso_year, iso_week) in sorted(week_buckets):
        monday = datetime.fromisocalendar(iso_year, iso_week, 1)
        sunday = monday + timedelta(days=6)
        week_stats = aggregate_week(
            week_buckets[(iso_year, iso_week)],
            monday.strftime("%Y-%m-%d"),
            sunday.strftime("%Y-%m-%d"),
        )
        stats.weeks.append(week_stats)
        stats.total_distance_km += week_stats.total_distance_km
        stats.total_moving_time_s += week_stats.total_moving_time_s
        stats.total_elevation_m += week_stats.total_elevation_m
        stats.run_count += week_stats.run_count
        stats.hard_run_count += week_stats.hard_run_count
        stats.easy_run_count += week_stats.easy_run_count
        if week_stats.average_hr:
            hr_values.append(week_stats.average_hr)
        if week_stats.max_hr:
            max_hr_values.append(week_stats.max_hr)

    if hr_values:
        stats.average_hr = sum(hr_values) / len(hr_values)
    if max_hr_values:
        stats.max_hr = max(max_hr_values)

    # highlights: gather all runs across all weeks
    all_runs = [r for w in stats.weeks for r in w.runs]
    if all_runs:
        stats.best_run = max(all_runs, key=lambda r: r.distance_km)
        runs_with_hr = [r for r in all_runs if r.avg_hr is not None]
        if runs_with_hr:
            stats.hardest_run = max(runs_with_hr, key=lambda r: r.avg_hr)  # type: ignore[arg-type]

    return stats


def check_month_risks(
    stats: MonthlyStats,
    previous_month_km: float | None,
    rolling_3m_km: float | None,
) -> MonthlyStats:
    """Populate stats.risks and stats.observations for month-level signals."""
    risks = stats.risks
    obs = stats.observations

    # volume vs prior month
    if previous_month_km and previous_month_km > 0:
        ratio = stats.total_distance_km / previous_month_km
        pct = (ratio - 1) * 100
        sign = "+" if pct >= 0 else ""
        if ratio > 1.20:
            risks.append(
                f"Monthly distance jumped {pct:+.0f}% vs last month "
                f"({previous_month_km:.0f} → {stats.total_distance_km:.0f} km). "
                "More than +20% month-over-month is a meaningful load spike."
            )
        elif ratio < 0.70:
            obs.append(
                f"Monthly distance dropped {abs(pct):.0f}% vs last month "
                f"({previous_month_km:.0f} → {stats.total_distance_km:.0f} km)."
            )
        else:
            obs.append(
                f"Monthly distance {sign}{pct:.0f}% vs last month "
                f"({previous_month_km:.0f} → {stats.total_distance_km:.0f} km)."
            )

    # volume vs 3-month rolling average
    if rolling_3m_km and rolling_3m_km > 0:
        ratio3 = stats.total_distance_km / rolling_3m_km
        pct3 = (ratio3 - 1) * 100
        sign3 = "+" if pct3 >= 0 else ""
        if ratio3 > 1.25:
            risks.append(
                f"Monthly distance {stats.total_distance_km:.0f} km is "
                f"{pct3:.0f}% above 3-month average ({rolling_3m_km:.0f} km)."
            )
        else:
            obs.append(
                f"3-month average: {rolling_3m_km:.0f} km/month. "
                f"This month is {sign3}{pct3:.0f}% relative to that."
            )

    # any individual week with a spike
    for w in stats.weeks:
        if w.risks:
            obs.append(
                f"Week {w.week_start}: {len(w.risks)} risk signal(s) — "
                + "; ".join(w.risks)
            )

    # hard session density across the month
    hard_week_count = sum(1 for w in stats.weeks if w.hard_run_count >= 2)
    if hard_week_count >= 3:
        risks.append(
            f"{hard_week_count} weeks had 2+ hard sessions. "
            "Consistently high intensity across consecutive weeks increases injury risk."
        )

    return stats
