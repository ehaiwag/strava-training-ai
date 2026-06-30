"""Fetch activities from Strava API and upsert into the local SQLite database."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone

from strava_training_ai.config import DB_PATH
from strava_training_ai.database import (
    activities_missing_streams,
    get_conn,
    init_db,
    upsert_activity,
    upsert_stream,
)
from strava_training_ai.models import Activity, ActivityRow
from strava_training_ai.strava_client import StravaClient


def _to_row(data: dict) -> ActivityRow:
    activity = Activity.from_api(data)
    return ActivityRow(
        id=activity.id,
        name=activity.name,
        type=activity.type,
        sport_type=activity.sport_type,
        start_date=activity.start_date,
        start_date_local=activity.start_date_local,
        timezone=activity.timezone,
        distance_m=activity.distance_m,
        moving_time_s=activity.moving_time_s,
        elapsed_time_s=activity.elapsed_time_s,
        total_elevation_gain_m=activity.total_elevation_gain_m,
        average_speed_mps=activity.average_speed_mps,
        max_speed_mps=activity.max_speed_mps,
        average_heartrate=activity.average_heartrate,
        max_heartrate=activity.max_heartrate,
        average_cadence=activity.average_cadence,
        average_watts=activity.average_watts,
        kilojoules=activity.kilojoules,
        suffer_score=activity.suffer_score,
        perceived_exertion=activity.perceived_exertion,
        gear_id=activity.gear_id,
        raw_json=json.dumps(data),
    )


def sync_activities(days: int = 30) -> int:
    """Fetch activities from the last `days` days and upsert into the DB.

    Returns the number of activities processed.
    """
    init_db(DB_PATH)
    after_ts = int(time.time()) - days * 86400

    client = StravaClient()
    raw_activities = client.list_all_activities_since(after=after_ts)

    with get_conn(DB_PATH) as conn:
        for data in raw_activities:
            try:
                row = _to_row(data)
                upsert_activity(conn, row)
            except Exception as exc:
                print(f"  [warn] skipped activity {data.get('id')}: {exc}")

    return len(raw_activities)


def sync_streams(days: int = 14, force: bool = False) -> tuple[int, int]:
    """Fetch streams for recent runs that are missing them.

    Returns (fetched_count, skipped_count).
    """
    init_db(DB_PATH)
    since_iso = datetime.fromtimestamp(
        time.time() - days * 86400, tz=timezone.utc
    ).strftime("%Y-%m-%dT%H:%M:%SZ")

    client = StravaClient()
    fetched = 0
    skipped = 0

    with get_conn(DB_PATH) as conn:
        if force:
            # fetch all runs in range regardless of stream status
            from strava_training_ai.database import fetch_activities_since
            candidates = [
                a for a in fetch_activities_since(conn, since_iso)
                if a.get("sport_type") in ("Run", "TrailRun", "VirtualRun", "Treadmill")
            ]
        else:
            candidates = activities_missing_streams(conn, since_iso)

        for activity in candidates:
            activity_id = activity["id"]
            try:
                streams = client.get_activity_streams(activity_id)
                if not streams:
                    skipped += 1
                    continue
                for stream_type, stream_obj in streams.items():
                    data = stream_obj.get("data", []) if isinstance(stream_obj, dict) else stream_obj
                    upsert_stream(conn, activity_id, stream_type, data)
                fetched += 1
            except Exception as exc:
                print(f"  [warn] skipped streams for {activity_id}: {exc}")
                skipped += 1

    return fetched, skipped
