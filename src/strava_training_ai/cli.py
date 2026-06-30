"""Typer CLI entry points for strava-ai."""
from __future__ import annotations

import re
import time
from datetime import datetime, timezone, timedelta
from typing import Annotated, Optional

import typer
from rich.console import Console
from rich.table import Table

from strava_training_ai.config import DB_PATH, TOKEN_PATH

app = typer.Typer(
    name="strava-ai",
    help="Local Strava training analysis tool.",
    no_args_is_help=True,
)
console = Console()


@app.command()
def auth() -> None:
    """Authenticate with Strava via OAuth and save tokens locally."""
    from strava_training_ai.auth import run_oauth_flow
    from strava_training_ai.strava_client import StravaClient

    try:
        token = run_oauth_flow()
        athlete = StravaClient().get_athlete()
        name = f"{athlete.get('firstname', '')} {athlete.get('lastname', '')}".strip()
        console.print(f"[green]Authenticated as {name} (ID {athlete.get('id')}).[/green]")
        console.print(f"Tokens saved to [bold]{TOKEN_PATH}[/bold]")
    except Exception as exc:
        console.print(f"[red]Auth failed: {exc}[/red]")
        raise typer.Exit(1)


@app.command()
def sync(
    days: Annotated[int, typer.Option("--days", help="Number of days to sync")] = 30,
) -> None:
    """Sync recent activities from Strava into the local database."""
    from strava_training_ai.sync import sync_activities

    console.print(f"Syncing activities from the last [bold]{days}[/bold] days…")
    try:
        count = sync_activities(days=days)
        console.print(f"[green]Done.[/green] Processed {count} activities.")
    except Exception as exc:
        console.print(f"[red]Sync failed: {exc}[/red]")
        raise typer.Exit(1)


@app.command(name="sync-streams")
def sync_streams_cmd(
    days: Annotated[int, typer.Option("--days", help="Fetch streams for runs in last N days")] = 14,
    force: Annotated[bool, typer.Option("--force", help="Re-fetch even if streams already exist")] = False,
) -> None:
    """Fetch per-second stream data (HR, pace, cadence) for recent runs."""
    from strava_training_ai.sync import sync_streams

    console.print(
        f"Fetching streams for runs in the last [bold]{days}[/bold] days"
        + (" [dim](force)[/dim]" if force else "") + "…"
    )
    try:
        fetched, skipped = sync_streams(days=days, force=force)
        console.print(
            f"[green]Done.[/green] Fetched: {fetched} activities, skipped: {skipped}."
        )
    except Exception as exc:
        console.print(f"[red]Stream sync failed: {exc}[/red]")
        raise typer.Exit(1)


@app.command()
def recent(
    days: Annotated[int, typer.Option("--days", help="Number of days to look back")] = 14,
) -> None:
    """Print recent activities as a table."""
    from strava_training_ai.database import fetch_activities_since, get_conn, init_db

    init_db(DB_PATH)
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )

    with get_conn(DB_PATH) as conn:
        rows = fetch_activities_since(conn, since)

    if not rows:
        console.print(f"No activities in the last {days} days. Try [bold]strava-ai sync[/bold].")
        return

    table = Table(title=f"Activities — last {days} days", show_lines=False)
    table.add_column("Date", style="cyan", no_wrap=True)
    table.add_column("Name")
    table.add_column("Type")
    table.add_column("Dist (km)", justify="right")
    table.add_column("Time", justify="right")
    table.add_column("Pace /km", justify="right")
    table.add_column("Avg HR", justify="right")

    for r in rows:
        dist_km = r["distance_m"] / 1000
        moving_s = r["moving_time_s"]
        mins, secs = divmod(moving_s, 60)
        hours, mins = divmod(mins, 60)
        duration = f"{hours}h{mins:02d}m" if hours else f"{mins}m{secs:02d}s"

        pace_str = ""
        if dist_km > 0.1:
            pace_s_per_km = moving_s / dist_km
            pm, ps = divmod(int(pace_s_per_km), 60)
            pace_str = f"{pm}:{ps:02d}"

        hr_str = f"{r['average_heartrate']:.0f}" if r["average_heartrate"] else "—"
        date_str = r["start_date_local"][:10] if r["start_date_local"] else r["start_date"][:10]

        table.add_row(
            date_str,
            r["name"],
            r["sport_type"] or r["type"],
            f"{dist_km:.2f}",
            duration,
            pace_str,
            hr_str,
        )

    console.print(table)


def _resolve_week(week_str: str) -> tuple[str, str, str]:
    """Parse 'YYYY-Www' and return (week_label, start_iso, end_iso)."""
    m = re.fullmatch(r"(\d{4})-W(\d{2})", week_str)
    if not m:
        raise ValueError(f"Week must be in YYYY-Www format, got: {week_str!r}")
    year, week = int(m.group(1)), int(m.group(2))
    monday = datetime.fromisocalendar(year, week, 1).replace(tzinfo=timezone.utc)
    sunday = monday + timedelta(days=6, hours=23, minutes=59, seconds=59)
    return (
        week_str,
        monday.strftime("%Y-%m-%dT%H:%M:%SZ"),
        sunday.strftime("%Y-%m-%dT%H:%M:%SZ"),
    )


def _build_week_stats(week_label: str, start_iso: str, end_iso: str):
    """Load DB data, aggregate, and run risk checks.

    Returns (stats, previous, rolling_4w_km, stream_metrics).
    stream_metrics is {activity_id: {hr_drift, hr_drift_flag, ...}}.
    """
    from strava_training_ai.analysis import (
        aggregate_week,
        analyze_activity_streams,
        check_risks,
    )
    from strava_training_ai.database import (
        fetch_activities_in_range,
        fetch_streams,
        fetch_week_history,
        get_conn,
        init_db,
    )

    init_db(DB_PATH)
    with get_conn(DB_PATH) as conn:
        activities = fetch_activities_in_range(conn, start_iso, end_iso)
        history = fetch_week_history(conn, start_iso, n_weeks=5)
        # load streams for each activity in range
        stream_metrics: dict[int, dict] = {}
        for a in activities:
            streams = fetch_streams(conn, a["id"])
            if streams:
                stream_metrics[a["id"]] = analyze_activity_streams(streams)

    week_start_date = start_iso[:10]
    week_end_date = end_iso[:10]
    current = aggregate_week(activities, week_start_date, week_end_date)

    # previous week
    previous = None
    if history and history[0]:
        pw_start = (datetime.fromisoformat(start_iso) - timedelta(days=7)).strftime("%Y-%m-%d")
        pw_end = (datetime.fromisoformat(start_iso) - timedelta(days=1)).strftime("%Y-%m-%d")
        previous = aggregate_week(history[0], pw_start, pw_end)

    # 4-week rolling average (weeks 1-4 in history)
    rolling_4w_km: float | None = None
    valid_weeks = [
        aggregate_week(w, "", "").total_distance_km
        for w in history[1:5]
        if w
    ]
    if valid_weeks:
        rolling_4w_km = sum(valid_weeks) / len(valid_weeks)

    check_risks(current, previous, rolling_4w_km)
    return current, previous, rolling_4w_km, stream_metrics


@app.command()
def week(
    start: Annotated[str, typer.Option("--start", help="Week start date YYYY-MM-DD")] = "",
    end: Annotated[str, typer.Option("--end", help="Week end date YYYY-MM-DD")] = "",
    week_str: Annotated[Optional[str], typer.Option("--week", help="ISO week YYYY-Www")] = None,
) -> None:
    """Show a structured weekly summary from cached data."""
    from strava_training_ai.analysis import aggregate_week, check_risks, generate_recommendation
    from strava_training_ai.database import (
        fetch_activities_in_range,
        fetch_week_history,
        get_conn,
        init_db,
    )

    try:
        if week_str:
            week_label, start_iso, end_iso = _resolve_week(week_str)
        elif start and end:
            start_iso = f"{start}T00:00:00Z"
            end_iso = f"{end}T23:59:59Z"
            week_label = start
        else:
            # default: current ISO week
            now = datetime.now(timezone.utc)
            y, w, _ = now.isocalendar()
            week_label, start_iso, end_iso = _resolve_week(f"{y}-W{w:02d}")

        current, previous, rolling_4w_km, stream_metrics = _build_week_stats(
            week_label, start_iso, end_iso
        )
        recs = generate_recommendation(current, previous)

    except Exception as exc:
        console.print(f"[red]Error: {exc}[/red]")
        raise typer.Exit(1)

    if current.run_count == 0:
        console.print(
            f"[yellow]No runs found for {week_label}. "
            "Run [bold]strava-ai sync[/bold] to fetch more data.[/yellow]"
        )
        return

    console.print(f"\n[bold cyan]Weekly Summary — {week_label}[/bold cyan]")
    console.print(f"[dim]{current.week_start} → {current.week_end}[/dim]\n")

    from strava_training_ai.analysis import format_duration, format_pace

    table = Table(show_header=False, box=None, padding=(0, 2))
    table.add_column("Field", style="bold")
    table.add_column("Value")
    table.add_row("Total distance", f"{current.total_distance_km:.1f} km")
    table.add_row("Moving time", format_duration(current.total_moving_time_s))
    table.add_row("Runs", str(current.run_count))
    long_str = (
        f"{current.long_run.distance_km:.1f} km ({current.long_run.name})"
        if current.long_run else "—"
    )
    table.add_row("Longest run", long_str)
    table.add_row("Hard sessions", str(current.hard_run_count))
    table.add_row("Easy runs", str(current.easy_run_count))
    table.add_row("Elevation gain", f"{current.total_elevation_m:.0f} m")
    table.add_row(
        "Average HR",
        f"{current.average_hr:.0f} bpm" if current.average_hr else "—",
    )
    streams_with_drift = [
        (aid, m) for aid, m in stream_metrics.items() if m.get("hr_drift_flag")
    ]
    if streams_with_drift:
        table.add_row(
            "HR drift flags",
            f"{len(streams_with_drift)} run(s) show cardiac drift (>8%)",
        )
    console.print(table)

    if previous:
        delta = current.total_distance_km - previous.total_distance_km
        pct = delta / previous.total_distance_km * 100 if previous.total_distance_km else 0
        sign = "+" if delta >= 0 else ""
        console.print(
            f"\n[dim]vs last week: {sign}{delta:.1f} km ({sign}{pct:.0f}%)[/dim]"
        )
    if rolling_4w_km:
        console.print(f"[dim]4-week avg: {rolling_4w_km:.1f} km/week[/dim]")

    if current.risks:
        console.print("\n[bold red]Risk signals:[/bold red]")
        for r in current.risks:
            console.print(f"  [red]⚠  {r}[/red]")
    else:
        console.print("\n[green]No risk signals.[/green]")

    console.print("\n[bold]Recommendations:[/bold]")
    for rec in recs:
        console.print(f"  • {rec}")


@app.command()
def report(
    week_str: Annotated[str, typer.Option("--week", help="ISO week YYYY-Www")] = "",
    month_str: Annotated[str, typer.Option("--month", help="Calendar month YYYY-MM")] = "",
) -> None:
    """Generate a Markdown report and save it to ~/.strava-ai/reports/.

    Use --week for a weekly report (e.g. --week 2026-W26).
    Use --month for a monthly report (e.g. --month 2026-06).
    Defaults to the current ISO week when neither flag is given.
    """
    if month_str:
        _report_monthly(month_str)
    else:
        _report_weekly(week_str)


def _report_weekly(week_str: str) -> None:
    from strava_training_ai.analysis import generate_recommendation
    from strava_training_ai.reports import render_report, save_report

    try:
        if not week_str:
            now = datetime.now(timezone.utc)
            y, w, _ = now.isocalendar()
            week_str = f"{y}-W{w:02d}"

        week_label, start_iso, end_iso = _resolve_week(week_str)
        current, previous, rolling_4w_km, stream_metrics = _build_week_stats(
            week_label, start_iso, end_iso
        )
        recs = generate_recommendation(current, previous)

    except Exception as exc:
        console.print(f"[red]Error: {exc}[/red]")
        raise typer.Exit(1)

    if current.run_count == 0:
        console.print(
            f"[yellow]No runs found for {week_label}. "
            "Run [bold]strava-ai sync[/bold] to fetch more data.[/yellow]"
        )
        return

    md = render_report(week_label, current, previous, rolling_4w_km, recs, stream_metrics)
    path = save_report(week_label, md)
    console.print(f"[green]Report saved:[/green] {path}")
    console.print()
    console.print(md)


def _report_monthly(month_str: str) -> None:
    import calendar as _cal
    import re
    from strava_training_ai.analysis import (
        aggregate_month,
        check_month_risks,
    )
    from strava_training_ai.database import (
        fetch_activities_in_range,
        fetch_month_history,
        fetch_streams,
        get_conn,
        init_db,
    )
    from strava_training_ai.analysis import analyze_activity_streams
    from strava_training_ai.reports import render_monthly_report, save_report

    m = re.fullmatch(r"(\d{4})-(\d{2})", month_str)
    if not m:
        console.print("[red]--month must be YYYY-MM format, e.g. 2026-06[/red]")
        raise typer.Exit(1)
    year, month = int(m.group(1)), int(m.group(2))
    if not 1 <= month <= 12:
        console.print("[red]Month must be between 01 and 12[/red]")
        raise typer.Exit(1)

    try:
        _, last_day = _cal.monthrange(year, month)
        start_iso = f"{year}-{month:02d}-01T00:00:00Z"
        end_iso = f"{year}-{month:02d}-{last_day:02d}T23:59:59Z"

        init_db(DB_PATH)
        with get_conn(DB_PATH) as conn:
            activities = fetch_activities_in_range(conn, start_iso, end_iso)
            history = fetch_month_history(conn, year, month, n_months=4)
            stream_metrics: dict[int, dict] = {}
            for a in activities:
                streams = fetch_streams(conn, a["id"])
                if streams:
                    stream_metrics[a["id"]] = analyze_activity_streams(streams)

        stats = aggregate_month(activities, year, month)

        previous_month_km: float | None = None
        if history and history[0]:
            from strava_training_ai.analysis import aggregate_week
            prev_stats = aggregate_month(history[0], year, month)
            previous_month_km = prev_stats.total_distance_km

        rolling_3m_km: float | None = None
        valid = [
            aggregate_month(h, year, month).total_distance_km
            for h in history[1:4] if h
        ]
        if valid:
            rolling_3m_km = sum(valid) / len(valid)

        check_month_risks(stats, previous_month_km, rolling_3m_km)

    except Exception as exc:
        console.print(f"[red]Error: {exc}[/red]")
        raise typer.Exit(1)

    if stats.run_count == 0:
        console.print(
            f"[yellow]No runs found for {month_str}. "
            "Run [bold]strava-ai sync --days 60[/bold] to fetch more data.[/yellow]"
        )
        return

    md = render_monthly_report(stats, previous_month_km, rolling_3m_km, stream_metrics)
    path = save_report(month_str, md)
    console.print(f"[green]Report saved:[/green] {path}")
    console.print()
    console.print(md)
