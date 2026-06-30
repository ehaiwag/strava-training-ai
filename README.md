# Strava Training AI

A local CLI tool to sync your Strava activities, analyze weekly and monthly training, and generate practical Markdown reports — designed to work alongside AI coding tools like Claude Code.

## Prerequisites

- Python 3.11 or later
- [uv](https://docs.astral.sh/uv/getting-started/installation/) (Python package manager)

Install `uv` if you don't have it:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

## Setup

### 1. Clone the repository

```bash
git clone https://github.com/ehaiwag/strava-training-ai.git
cd strava-training-ai
```

### 2. Install dependencies

```bash
uv sync --no-editable
uv run --no-editable python scripts/doctor.py
```

For running tests, also install dev dependencies:

```bash
uv sync --all-extras --no-editable
uv run --no-editable pytest -q
```

### 3. Create a Strava API application

1. Go to https://www.strava.com/settings/api
2. Click **Create App**.
3. Fill in any name and description.
4. Set **Website** to `http://localhost` (Strava requires a value; it is not visited).
5. Set **Authorization Callback Domain** to `localhost`.
6. Note your **Client ID** and **Client Secret**.

### 4. Configure credentials

```bash
cp .env.example .env
```

Edit `.env` and fill in your values:

```
STRAVA_CLIENT_ID=your_client_id
STRAVA_CLIENT_SECRET=your_client_secret
STRAVA_REDIRECT_URI=http://localhost:8080/callback
```

The `.env` file is gitignored and never committed. Tokens are stored separately under `~/.strava-ai/tokens.json`.

### 5. Authenticate with Strava

```bash
uv run --no-editable strava-ai auth
```

This opens a browser, asks you to authorise the app, and saves tokens to `~/.strava-ai/tokens.json`. You only need to do this once — tokens are refreshed automatically.

## Usage

### Sync recent activities

```bash
uv run --no-editable strava-ai sync --days 30
```

Fetches activities from the last N days and stores them in `~/.strava-ai/strava.db`.

### Sync stream data (HR, pace, cadence per second)

```bash
uv run --no-editable strava-ai sync-streams --days 14

# Re-fetch streams that already exist:
uv run --no-editable strava-ai sync-streams --days 14 --force
```

Stream data enables cardiac drift analysis in reports. Run this after `sync`.

### View recent activities

```bash
uv run --no-editable strava-ai recent --days 14
```

Prints a table of recent activities with date, name, type, distance, pace, and average HR.

### Show a weekly summary

```bash
uv run --no-editable strava-ai week --week 2026-W26
uv run --no-editable strava-ai week                              # defaults to current ISO week
uv run --no-editable strava-ai week --start 2026-06-22 --end 2026-06-28
```

### Generate a weekly Markdown report

```bash
uv run --no-editable strava-ai report --week 2026-W26
```

Saved to `~/.strava-ai/reports/2026-W26.md`. Includes risk signals, cardiac drift flags (if stream data is available), and next-week recommendations.

### Generate a monthly Markdown report

```bash
uv run --no-editable strava-ai report --month 2026-06
```

Saved to `~/.strava-ai/reports/2026-06.md`. Includes a week-by-week breakdown, longest run, highest-effort run, and month-level risk signals.

## Typical first-run workflow

```bash
uv run --no-editable strava-ai auth
uv run --no-editable strava-ai sync --days 60
uv run --no-editable strava-ai sync-streams --days 30
uv run --no-editable strava-ai report --month 2026-06
uv run --no-editable strava-ai report --week 2026-W26
```

## Data storage

All personal data is stored locally and is never committed to git.

| Path | Contents |
|---|---|
| `~/.strava-ai/tokens.json` | OAuth access/refresh tokens |
| `~/.strava-ai/strava.db` | SQLite activity cache |
| `~/.strava-ai/reports/` | Generated Markdown reports |

## Running tests

```bash
uv run --no-editable pytest -v
```

## Troubleshooting setup

This project uses a `src/` layout. Some Python/uv/macOS combinations can fail to
load editable-install `.pth` files, which shows up as:

```text
ModuleNotFoundError: No module named 'strava_training_ai'
```

Use the non-editable install path shown above:

```bash
uv sync --no-editable
uv run --no-editable python scripts/doctor.py
```

For normal CLI usage, prefer `uv run --no-editable strava-ai ...`. This copies
the package into the virtual environment instead of relying on editable import
hooks, so a fresh clone behaves like an installed application.

## MCP server

The MCP server exposes all tools to Claude Desktop, Claude Code, or any MCP-compatible client. It uses the same internal functions as the CLI — no duplicated logic.

### Configure Claude Desktop

Add to `~/Library/Application Support/Claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "strava-training-ai": {
      "command": "uv",
      "args": [
        "--directory",
        "/absolute/path/to/strava-training-ai",
        "run",
        "--no-editable",
        "strava-ai-mcp"
      ]
    }
  }
}
```

Replace `/absolute/path/to/strava-training-ai` with the actual path on your machine (e.g. `/Users/you/projects/strava-training-ai`). Restart Claude Desktop after saving.

### Configure Claude Code (MCP)

```bash
claude mcp add strava-training-ai -- uv --directory /absolute/path/to/strava-training-ai run --no-editable strava-ai-mcp
```

### Available MCP tools

| Tool | Description |
|---|---|
| `sync_strava_data(days)` | Fetch recent activities from Strava |
| `sync_strava_streams(days, force)` | Fetch per-second stream data |
| `get_recent_activities(days)` | List recent activities as JSON |
| `get_activity_detail(activity_id)` | Full stored data for one activity |
| `get_activity_streams(activity_id, mode, every_n)` | Stored streams for one activity; `mode` can be `preview`, `full`, or `downsampled` |
| `analyze_race_activity(activity_id, race_distance_m)` | Race split analysis with segment pacing, HR milestones, cadence, power, and fastest windows |
| `compare_similar_races(activity_id, race_distance_m, distance_tolerance_m, days)` | Compare similar-distance races against a reference activity |
| `get_pre_race_context(activity_id, weeks)` | Summarise training volume, hard runs, long run, and final-week load before a race |
| `get_weekly_summary(start_date, end_date)` | Aggregated weekly stats + risks as JSON |
| `analyze_training_week(start_date, end_date)` | Alias for `get_weekly_summary` |
| `generate_weekly_report(start_date, end_date)` | Full Markdown weekly report |
| `generate_monthly_report(month)` | Full Markdown monthly report (e.g. `month="2026-06"`) |

## Project structure

```
src/strava_training_ai/
  cli.py           — Typer CLI entry points
  config.py        — Paths and env config
  auth.py          — OAuth flow and token management
  strava_client.py — Strava API HTTP client
  database.py      — SQLite schema and queries
  sync.py          — Activity fetch and stream sync
  models.py        — Pydantic data models
  analysis.py      — Weekly/monthly aggregation and risk heuristics
  reports.py       — Markdown report rendering
  mcp_server.py    — MCP server tools

tests/
  test_analysis.py  — Aggregation, classification, risk heuristics
  test_database.py  — Schema, upsert, fetch
  test_streams.py   — HR drift, stream DB helpers
  test_reports.py   — Weekly report rendering
  test_monthly.py   — Monthly aggregation and report rendering
  test_mcp.py       — MCP tool registration and error handling
```
