# Strava Training AI

A local CLI tool to sync your Strava activities, analyze weekly training, and generate practical reports — designed to be used alongside AI coding tools like Claude Code.

## Setup

### 1. Create a Strava API application

1. Go to https://www.strava.com/settings/api
2. Create a new application.
3. Set **Authorization Callback Domain** to `localhost`.
4. Note your **Client ID** and **Client Secret**.

### 2. Install dependencies

```bash
# Requires Python 3.11+ and uv
uv sync
```

### 3. Configure credentials

```bash
cp .env.example .env
# Edit .env and fill in STRAVA_CLIENT_ID, STRAVA_CLIENT_SECRET
```

The `.env` file is gitignored. Tokens are stored separately under `~/.strava-ai/tokens.json`.

## Usage

### Authenticate with Strava

```bash
uv run strava-ai auth
```

Opens a browser for Strava OAuth, saves tokens to `~/.strava-ai/tokens.json`.

### Sync recent activities

```bash
uv run strava-ai sync --days 30
```

Fetches activities from the last N days and stores them in `~/.strava-ai/strava.db`.

### Sync stream data (HR, pace, cadence per second)

```bash
uv run strava-ai sync-streams --days 14
# Re-fetch existing streams:
uv run strava-ai sync-streams --days 14 --force
```

### View recent activities

```bash
uv run strava-ai recent --days 14
```

### Show a weekly summary

```bash
uv run strava-ai week --week 2026-W26
uv run strava-ai week               # defaults to current ISO week
uv run strava-ai week --start 2026-06-22 --end 2026-06-28
```

### Generate a Markdown report

```bash
uv run strava-ai report --week 2026-W26
```

Saved to `~/.strava-ai/reports/2026-W26.md`.

## MCP server (Phase 8)

The MCP server exposes all tools to Claude Desktop, Claude Code, or any MCP-compatible client.

### Configure Claude Desktop

Add to `~/Library/Application Support/Claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "strava-training-ai": {
      "command": "uv",
      "args": [
        "--directory",
        "/path/to/strava-training-ai",
        "run",
        "strava-ai-mcp"
      ]
    }
  }
}
```

Replace `/path/to/strava-training-ai` with the actual project path.

### Configure Claude Code (MCP)

```bash
claude mcp add strava-training-ai -- uv --directory /path/to/strava-training-ai run strava-ai-mcp
```

### Available MCP tools

| Tool | Description |
|---|---|
| `sync_strava_data(days)` | Fetch recent activities from Strava |
| `sync_strava_streams(days, force)` | Fetch per-second stream data |
| `get_recent_activities(days)` | List recent activities as JSON |
| `get_activity_detail(activity_id)` | Full stored data for one activity |
| `get_activity_streams(activity_id)` | Stored streams preview for one activity |
| `get_weekly_summary(start_date, end_date)` | Aggregated weekly stats + risks as JSON |
| `analyze_training_week(start_date, end_date)` | Same as get_weekly_summary |
| `generate_weekly_report(start_date, end_date)` | Full Markdown weekly report |

Prints a table of recent activities with date, name, distance, pace, and HR.

## Data storage

| Path | Contents |
|---|---|
| `~/.strava-ai/tokens.json` | OAuth access/refresh tokens (gitignored) |
| `~/.strava-ai/strava.db` | SQLite activity cache (gitignored) |
| `~/.strava-ai/reports/` | Generated Markdown reports (gitignored) |

## Running tests

```bash
uv run pytest -v
```

## Project structure

```
src/strava_training_ai/
  cli.py           — Typer CLI entry points
  config.py        — Paths and env config
  auth.py          — OAuth flow and token management
  strava_client.py — Strava API HTTP client
  database.py      — SQLite schema and queries
  sync.py          — Activity fetch and upsert logic
  models.py        — Pydantic data models
  analysis.py      — (Phase 5) Training analysis
  reports.py       — (Phase 6) Markdown report generation
  mcp_server.py    — (Phase 8) MCP server
```
