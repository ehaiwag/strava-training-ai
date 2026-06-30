"""SQLite schema creation and query helpers."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Generator

from strava_training_ai.models import ActivityRow


_DDL = """
CREATE TABLE IF NOT EXISTS activities (
    id                      INTEGER PRIMARY KEY,
    name                    TEXT    NOT NULL DEFAULT '',
    type                    TEXT    NOT NULL DEFAULT '',
    sport_type              TEXT    NOT NULL DEFAULT '',
    start_date              TEXT    NOT NULL DEFAULT '',
    start_date_local        TEXT    NOT NULL DEFAULT '',
    timezone                TEXT    NOT NULL DEFAULT '',
    distance_m              REAL    NOT NULL DEFAULT 0,
    moving_time_s           INTEGER NOT NULL DEFAULT 0,
    elapsed_time_s          INTEGER NOT NULL DEFAULT 0,
    total_elevation_gain_m  REAL    NOT NULL DEFAULT 0,
    average_speed_mps       REAL    NOT NULL DEFAULT 0,
    max_speed_mps           REAL    NOT NULL DEFAULT 0,
    average_heartrate       REAL,
    max_heartrate           REAL,
    average_cadence         REAL,
    average_watts           REAL,
    kilojoules              REAL,
    suffer_score            INTEGER,
    perceived_exertion      REAL,
    gear_id                 TEXT,
    raw_json                TEXT    NOT NULL DEFAULT '{}',
    created_at              TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at              TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS streams (
    activity_id  INTEGER NOT NULL,
    stream_type  TEXT    NOT NULL,
    data_json    TEXT    NOT NULL DEFAULT '[]',
    created_at   TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at   TEXT    NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (activity_id, stream_type)
);

CREATE TABLE IF NOT EXISTS weekly_summaries (
    week_start              TEXT PRIMARY KEY,
    week_end                TEXT    NOT NULL,
    total_distance_km       REAL    NOT NULL DEFAULT 0,
    total_moving_time_h     REAL    NOT NULL DEFAULT 0,
    total_elevation_gain_m  REAL    NOT NULL DEFAULT 0,
    run_count               INTEGER NOT NULL DEFAULT 0,
    hard_run_count          INTEGER NOT NULL DEFAULT 0,
    easy_run_count          INTEGER NOT NULL DEFAULT 0,
    long_run_distance_km    REAL    NOT NULL DEFAULT 0,
    average_hr              REAL,
    max_hr                  REAL,
    notes_json              TEXT    NOT NULL DEFAULT '{}',
    created_at              TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at              TEXT    NOT NULL DEFAULT (datetime('now'))
);
"""


@contextmanager
def get_conn(db_path: Path) -> Generator[sqlite3.Connection, None, None]:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path) -> None:
    with get_conn(db_path) as conn:
        conn.executescript(_DDL)


def upsert_activity(conn: sqlite3.Connection, row: ActivityRow) -> None:
    conn.execute(
        """
        INSERT INTO activities (
            id, name, type, sport_type, start_date, start_date_local,
            timezone, distance_m, moving_time_s, elapsed_time_s,
            total_elevation_gain_m, average_speed_mps, max_speed_mps,
            average_heartrate, max_heartrate, average_cadence, average_watts,
            kilojoules, suffer_score, perceived_exertion, gear_id, raw_json,
            updated_at
        ) VALUES (
            :id, :name, :type, :sport_type, :start_date, :start_date_local,
            :timezone, :distance_m, :moving_time_s, :elapsed_time_s,
            :total_elevation_gain_m, :average_speed_mps, :max_speed_mps,
            :average_heartrate, :max_heartrate, :average_cadence, :average_watts,
            :kilojoules, :suffer_score, :perceived_exertion, :gear_id, :raw_json,
            datetime('now')
        )
        ON CONFLICT(id) DO UPDATE SET
            name                   = excluded.name,
            type                   = excluded.type,
            sport_type             = excluded.sport_type,
            start_date             = excluded.start_date,
            start_date_local       = excluded.start_date_local,
            timezone               = excluded.timezone,
            distance_m             = excluded.distance_m,
            moving_time_s          = excluded.moving_time_s,
            elapsed_time_s         = excluded.elapsed_time_s,
            total_elevation_gain_m = excluded.total_elevation_gain_m,
            average_speed_mps      = excluded.average_speed_mps,
            max_speed_mps          = excluded.max_speed_mps,
            average_heartrate      = excluded.average_heartrate,
            max_heartrate          = excluded.max_heartrate,
            average_cadence        = excluded.average_cadence,
            average_watts          = excluded.average_watts,
            kilojoules             = excluded.kilojoules,
            suffer_score           = excluded.suffer_score,
            perceived_exertion     = excluded.perceived_exertion,
            gear_id                = excluded.gear_id,
            raw_json               = excluded.raw_json,
            updated_at             = datetime('now')
        """,
        row.model_dump(),
    )


def fetch_activities_since(
    conn: sqlite3.Connection, since_iso: str
) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM activities WHERE start_date >= ? ORDER BY start_date DESC",
        (since_iso,),
    ).fetchall()
    return [dict(r) for r in rows]


def fetch_activity(conn: sqlite3.Connection, activity_id: int) -> dict | None:
    """Return one activity row by ID, or None if missing."""
    row = conn.execute(
        "SELECT * FROM activities WHERE id = ?", (activity_id,)
    ).fetchone()
    return dict(row) if row else None


def count_activities(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM activities").fetchone()[0]


def fetch_activities_in_range(
    conn: sqlite3.Connection, start_iso: str, end_iso: str
) -> list[dict]:
    """Return activities whose start_date falls within [start_iso, end_iso]."""
    rows = conn.execute(
        """
        SELECT * FROM activities
        WHERE start_date >= ? AND start_date <= ?
        ORDER BY start_date ASC
        """,
        (start_iso, end_iso),
    ).fetchall()
    return [dict(r) for r in rows]


def fetch_similar_run_activities(
    conn: sqlite3.Connection,
    target_distance_m: float,
    start_iso: str,
    end_iso: str,
    tolerance_m: float = 150.0,
) -> list[dict]:
    """Return run activities near target_distance_m in a date range."""
    rows = conn.execute(
        """
        SELECT * FROM activities
        WHERE start_date >= ? AND start_date <= ?
          AND sport_type IN ('Run', 'TrailRun', 'VirtualRun', 'Treadmill')
          AND distance_m BETWEEN ? AND ?
        ORDER BY start_date ASC
        """,
        (
            start_iso,
            end_iso,
            max(0, target_distance_m - tolerance_m),
            target_distance_m + tolerance_m,
        ),
    ).fetchall()
    return [dict(r) for r in rows]


def fetch_week_history(
    conn: sqlite3.Connection, before_start_iso: str, n_weeks: int
) -> list[list[dict]]:
    """Return up to n_weeks of activity lists for weeks immediately preceding before_start_iso.

    Index 0 = most recent preceding week, index n-1 = oldest.
    """
    from datetime import datetime, timedelta, timezone

    start_dt = datetime.fromisoformat(
        before_start_iso.replace("Z", "+00:00") if before_start_iso.endswith("Z") else before_start_iso
    )
    weeks: list[list[dict]] = []
    for i in range(1, n_weeks + 1):
        week_end = start_dt - timedelta(days=(i - 1) * 7 + 1)
        week_start = week_end - timedelta(days=6)
        rows = fetch_activities_in_range(
            conn,
            week_start.strftime("%Y-%m-%dT00:00:00Z"),
            week_end.strftime("%Y-%m-%dT23:59:59Z"),
        )
        weeks.append(rows)
    return weeks


# ── streams ───────────────────────────────────────────────────────────────────

def upsert_stream(
    conn: sqlite3.Connection,
    activity_id: int,
    stream_type: str,
    data: list[Any],
) -> None:
    conn.execute(
        """
        INSERT INTO streams (activity_id, stream_type, data_json, updated_at)
        VALUES (?, ?, ?, datetime('now'))
        ON CONFLICT(activity_id, stream_type) DO UPDATE SET
            data_json  = excluded.data_json,
            updated_at = datetime('now')
        """,
        (activity_id, stream_type, json.dumps(data)),
    )


def fetch_streams(
    conn: sqlite3.Connection, activity_id: int
) -> dict[str, list[Any]]:
    """Return all stored streams for an activity as {stream_type: [data]}."""
    rows = conn.execute(
        "SELECT stream_type, data_json FROM streams WHERE activity_id = ?",
        (activity_id,),
    ).fetchall()
    return {r["stream_type"]: json.loads(r["data_json"]) for r in rows}


def activities_missing_streams(
    conn: sqlite3.Connection, since_iso: str
) -> list[dict]:
    """Return run activities since `since_iso` that have no heartrate stream."""
    rows = conn.execute(
        """
        SELECT a.*
        FROM activities a
        WHERE a.start_date >= ?
          AND a.sport_type IN ('Run', 'TrailRun', 'VirtualRun', 'Treadmill')
          AND NOT EXISTS (
              SELECT 1 FROM streams s
              WHERE s.activity_id = a.id AND s.stream_type = 'heartrate'
          )
        ORDER BY a.start_date DESC
        """,
        (since_iso,),
    ).fetchall()
    return [dict(r) for r in rows]


def fetch_month_history(
    conn: sqlite3.Connection,
    year: int,
    month: int,
    n_months: int,
) -> list[list[dict]]:
    """Return up to n_months of activity lists for months preceding (year, month).

    Index 0 = most recent preceding month.
    """
    import calendar as _cal
    result: list[list[dict]] = []
    y, m = year, month
    for _ in range(n_months):
        m -= 1
        if m == 0:
            m = 12
            y -= 1
        _, last_day = _cal.monthrange(y, m)
        rows = fetch_activities_in_range(
            conn,
            f"{y}-{m:02d}-01T00:00:00Z",
            f"{y}-{m:02d}-{last_day:02d}T23:59:59Z",
        )
        result.append(rows)
    return result
