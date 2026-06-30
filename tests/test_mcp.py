"""Tests for MCP server tool registration and basic invocability."""
from __future__ import annotations

import json

import pytest

from strava_training_ai.mcp_server import mcp


class TestMcpToolRegistration:
    """Verify all required tools are registered on the MCP server."""

    def _tool_names(self) -> set[str]:
        return {t.name for t in mcp._tool_manager.list_tools()}

    def test_sync_strava_data_registered(self):
        assert "sync_strava_data" in self._tool_names()

    def test_sync_strava_streams_registered(self):
        assert "sync_strava_streams" in self._tool_names()

    def test_get_recent_activities_registered(self):
        assert "get_recent_activities" in self._tool_names()

    def test_get_activity_detail_registered(self):
        assert "get_activity_detail" in self._tool_names()

    def test_get_activity_streams_registered(self):
        assert "get_activity_streams" in self._tool_names()

    def test_analyze_race_activity_registered(self):
        assert "analyze_race_activity" in self._tool_names()

    def test_compare_similar_races_registered(self):
        assert "compare_similar_races" in self._tool_names()

    def test_get_pre_race_context_registered(self):
        assert "get_pre_race_context" in self._tool_names()

    def test_get_weekly_summary_registered(self):
        assert "get_weekly_summary" in self._tool_names()

    def test_analyze_training_week_registered(self):
        assert "analyze_training_week" in self._tool_names()

    def test_generate_weekly_report_registered(self):
        assert "generate_weekly_report" in self._tool_names()

    def test_core_tools_present(self):
        expected = {
            "sync_strava_data",
            "sync_strava_streams",
            "get_recent_activities",
            "get_activity_detail",
            "get_activity_streams",
            "analyze_race_activity",
            "compare_similar_races",
            "get_pre_race_context",
            "get_weekly_summary",
            "analyze_training_week",
            "generate_weekly_report",
            "generate_monthly_report",
        }
        assert expected.issubset(self._tool_names())


class TestGetActivityDetailNoData:
    def test_missing_activity_returns_error_json(self):
        from strava_training_ai.mcp_server import get_activity_detail
        from strava_training_ai.config import DB_PATH
        from strava_training_ai.database import init_db

        init_db(DB_PATH)
        result = get_activity_detail(activity_id=999_999_999)
        data = json.loads(result)
        assert "error" in data


class TestGetActivityStreamsNoData:
    def test_missing_streams_returns_error_json(self):
        from strava_training_ai.mcp_server import get_activity_streams
        from strava_training_ai.config import DB_PATH
        from strava_training_ai.database import init_db

        init_db(DB_PATH)
        result = get_activity_streams(activity_id=999_999_999)
        data = json.loads(result)
        assert "error" in data
