"""Tests for race-specific split and comparison analysis."""
from __future__ import annotations

import pytest

from strava_training_ai.analysis import (
    analyze_race_streams,
    compare_race_analyses,
    interpolate_time_at_distance,
)


def _activity(**overrides):
    data = {
        "id": 123,
        "name": "Test Mile",
        "start_date": "2026-06-19T12:00:00Z",
        "start_date_local": "2026-06-19T20:00:00+08:00",
        "distance_m": 1600.0,
        "moving_time_s": 360,
    }
    data.update(overrides)
    return data


def _streams(split_times=(85, 90, 95, 90)):
    time = [0]
    distance = [0.0]
    heartrate = [120]
    cadence = [90]
    watts = [350]
    velocity = [0.0]

    elapsed = 0
    dist = 0.0
    for split in split_times:
        speed = 400 / split
        for _ in range(split):
            elapsed += 1
            dist += speed
            time.append(elapsed)
            distance.append(dist)
            heartrate.append(min(190, 120 + elapsed // 4))
            cadence.append(92)
            watts.append(380)
            velocity.append(speed)
    distance[-1] = 1600.0
    return {
        "time": time,
        "distance": distance,
        "heartrate": heartrate,
        "cadence": cadence,
        "watts": watts,
        "velocity_smooth": velocity,
    }


def test_interpolate_time_at_distance():
    assert interpolate_time_at_distance([0, 10], [0.0, 100.0], 50.0) == 5.0


def test_analyze_race_streams_returns_400m_segments():
    result = analyze_race_streams(
        _activity(moving_time_s=360),
        _streams(),
        race_distance_m=1600,
    )

    assert result["race_time_s"] == pytest.approx(360)
    assert result["race_time"] == "6:00.0"
    assert [s["split_s"] for s in result["segments"][:4]] == pytest.approx(
        [85, 90, 95, 90]
    )
    assert result["pacing"]["verdict"] == "fast start with third-lap fade"
    assert result["pacing"]["first_to_third_delta_s"] == 10
    assert result["hr_milestones"]["150"]["time_s"] is not None
    assert result["fastest_windows"]["400"]["duration_s"] == pytest.approx(85)


def test_compare_race_analyses_identifies_best():
    slower = analyze_race_streams(
        _activity(id=1, moving_time_s=370),
        _streams((90, 92, 94, 94)),
        race_distance_m=1600,
    )
    faster = analyze_race_streams(
        _activity(id=2, moving_time_s=360),
        _streams((85, 90, 95, 90)),
        race_distance_m=1600,
    )

    result = compare_race_analyses([slower, faster])

    assert result["count"] == 2
    assert result["best_activity_id"] == 2
    assert result["best_race_time"] == "6:00.0"
    assert result["races"][1]["400m_splits"] == [
        "1:25.0",
        "1:30.0",
        "1:35.0",
        "1:30.0",
    ]
