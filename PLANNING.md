# Project Plan: Personal Strava Training Analysis Tool

## 1. Goal

Build a local personal training analysis tool that allows my AI coding tools, especially Codex and Claude Code, to read my Strava running data and generate weekly training analysis and recommendations.

The tool should:

* Connect to Strava through the official Strava API.
* Sync my recent activities into a local database.
* Summarize weekly running data.
* Expose stable tools that Codex / Claude Code can call.
* Generate practical weekly training feedback.
* Keep my access tokens and personal data local.
* Be extensible toward MCP later.

The first version should be simple, reliable, and local-first.

## Repository Target

This project is intended to be pushed to my personal GitHub account:

https://github.com/ehaiwag/

Use a new repository name:

strava-training-ai

The repository should contain source code, documentation, tests, and examples only.

Do not commit:
- Strava tokens
- `.env`
- local SQLite database files
- personal activity data
- generated private reports

## 2. Non-goals

Do not build a public SaaS product.

Do not build a full training platform.

Do not require cloud deployment.

Do not over-engineer the first version.

Do not directly let the LLM handle raw OAuth tokens.

Do not depend on manual Strava file export unless the API fails.

## 3. Recommended Architecture

Use this architecture:

```text
Codex / Claude Code
        ↓
Local CLI or MCP tools
        ↓
Python Strava client
        ↓
SQLite local cache
        ↓
Weekly analysis logic
        ↓
Markdown report
```

The first implementation should be CLI-first.

MCP should be added after the API sync, database, and weekly analysis logic are stable.

## 4. Why CLI first, MCP second

Start with a Python CLI because it is easier to test, debug, and use directly.

Once the CLI works reliably, wrap the same functions as MCP tools.

The CLI should support commands like:

```bash
strava-ai auth
strava-ai sync --days 30
strava-ai recent --days 14
strava-ai week --start 2026-06-22 --end 2026-06-28
strava-ai report --week 2026-W26
```

Later, the MCP server can expose equivalent tools:

```text
sync_strava_data(days)
get_recent_activities(days)
get_weekly_summary(start_date, end_date)
get_activity_detail(activity_id)
analyze_training_week(start_date, end_date)
generate_weekly_report(start_date, end_date)
```

## 5. Local folder structure

Create the project like this:

```text
strava-training-ai/
  README.md
  pyproject.toml
  .env.example
  .gitignore
  AGENTS.md

  src/
    strava_training_ai/
      __init__.py
      cli.py
      config.py
      auth.py
      strava_client.py
      database.py
      sync.py
      models.py
      analysis.py
      reports.py
      mcp_server.py

  data/
    .gitkeep

  reports/
    .gitkeep

  tests/
    test_analysis.py
    test_database.py
```

## 6. Data storage

Use SQLite.

Default database path:

```text
~/.strava-ai/strava.db
```

Default token path:

```text
~/.strava-ai/tokens.json
```

Default report path:

```text
~/.strava-ai/reports/
```

Do not commit any personal data, token files, or local database files.

`.gitignore` must include:

```text
.env
*.db
tokens.json
data/
reports/
```

## 7. Environment variables

Use `.env` for Strava app credentials:

```text
STRAVA_CLIENT_ID=your_client_id
STRAVA_CLIENT_SECRET=your_client_secret
STRAVA_REDIRECT_URI=http://localhost:8080/callback
```

The access token and refresh token should be stored locally in:

```text
~/.strava-ai/tokens.json
```

## 8. Strava API scope

Use the minimum required scopes:

```text
read
activity:read_all
```

Optional later:

```text
profile:read_all
```

Do not request write permissions.

## 9. Database schema

Create these tables:

### activities

Fields:

```text
id
name
type
sport_type
start_date
start_date_local
timezone
distance_m
moving_time_s
elapsed_time_s
total_elevation_gain_m
average_speed_mps
max_speed_mps
average_heartrate
max_heartrate
average_cadence
average_watts
kilojoules
suffer_score
perceived_exertion
gear_id
raw_json
created_at
updated_at
```

### streams

Fields:

```text
activity_id
stream_type
data_json
created_at
updated_at
```

Supported stream types:

```text
time
distance
latlng
altitude
velocity_smooth
heartrate
cadence
watts
temp
moving
grade_smooth
```

### weekly_summaries

Fields:

```text
week_start
week_end
total_distance_km
total_moving_time_h
total_elevation_gain_m
run_count
hard_run_count
easy_run_count
long_run_distance_km
average_hr
max_hr
notes_json
created_at
updated_at
```

## 10. CLI commands

Implement these commands.

### `strava-ai auth`

Purpose:

* Open Strava OAuth URL.
* Receive callback locally.
* Save access token and refresh token.
* Verify connection by calling athlete endpoint.

### `strava-ai sync --days 30`

Purpose:

* Fetch activities from the last N days.
* Save activities into SQLite.
* Avoid duplicate rows.
* Refresh access token automatically when expired.
* Optionally fetch detailed activity data.

### `strava-ai sync-streams --days 14`

Purpose:

* Fetch activity streams for recent activities.
* Store stream data locally.
* Skip activities that already have streams unless `--force` is used.

### `strava-ai recent --days 14`

Purpose:

* Print recent activities in a readable table.
* Include date, name, type, distance, duration, average pace, average HR.

### `strava-ai week --start YYYY-MM-DD --end YYYY-MM-DD`

Purpose:

* Generate a structured weekly summary from cached data.
* Do not call Strava unless data is missing.
* Output JSON or readable text.

### `strava-ai report --week YYYY-Www`

Purpose:

* Generate a Markdown weekly report.
* Save it to:

```text
~/.strava-ai/reports/YYYY-Www.md
```

## 11. Weekly analysis rules

The weekly report should include:

```text
1. Week summary
2. Training load
3. Intensity distribution
4. Key sessions
5. Long run
6. Recovery spacing
7. Fatigue / injury risk signals
8. What looks good
9. What looks weak or risky
10. Recommendation for next week
```

The analysis should check:

* Total weekly distance.
* Number of runs.
* Longest run.
* Hard session count.
* Distance change vs previous week.
* Distance change vs previous 4-week average.
* Hard days too close together.
* Long run too large relative to weekly volume.
* Unusually high average HR.
* HR drift if stream data is available.
* Sudden elevation increase.
* Too much intensity.
* Missing easy runs.
* Missing recovery after hard sessions.

## 12. Training risk heuristics

Use simple heuristics first.

Flag risk if:

```text
weekly_distance > previous_week_distance * 1.15
```

Flag risk if:

```text
long_run_distance > weekly_distance * 0.35
```

Flag risk if:

```text
hard_run_count >= 3
```

Flag risk if:

```text
two hard sessions are within 48 hours
```

Flag risk if:

```text
average_hr is unusually high compared with similar pace runs
```

Flag risk if:

```text
elevation gain increased sharply compared with previous weeks
```

These are not medical conclusions. They are training signals.

## 13. Output style

The weekly report should be direct and practical.

Avoid vague coaching language.

Separate facts, interpretation, and recommendations.

Use this style:

```markdown
# Weekly Training Report: 2026-W26

## 1. Summary

- Total distance:
- Total moving time:
- Number of runs:
- Longest run:
- Hard sessions:
- Elevation gain:

## 2. Main observations

## 3. Risk signals

## 4. Recommendation for next week

## 5. Notes for Codex / Claude
```

## 14. MCP phase

After the CLI works, add `mcp_server.py`.

Expose these tools:

```text
sync_strava_data(days: int)
get_recent_activities(days: int)
get_weekly_summary(start_date: str, end_date: str)
get_activity_detail(activity_id: str)
get_activity_streams(activity_id: str)
analyze_training_week(start_date: str, end_date: str)
generate_weekly_report(start_date: str, end_date: str)
```

The MCP tools should call the same internal Python functions used by the CLI.

Do not duplicate business logic between CLI and MCP.

## 15. Codex / Claude usage instruction

Create `AGENTS.md` with this content:

```markdown
# Agent Instructions

This project is a local Strava training analysis tool.

When the user asks about running, weekly training, fatigue, Strava data, workout quality, or next-week planning, use the local Strava tools first.

Prefer cached local data over repeated API calls.

Do not expose access tokens.

Do not invent missing training data.

If data is missing, say exactly what is missing and suggest the command needed to sync it.

Weekly analysis should include:
- total distance
- total duration
- number of runs
- hard sessions
- long run
- comparison with previous week
- comparison with recent 4-week average
- fatigue or injury risk signals
- practical next-week recommendation

Keep analysis direct and evidence-based.
Separate facts, assumptions, and recommendations.
```

## 16. Implementation order

Build in this order:

### Phase 1: Project setup

* Create Python project.
* Add `pyproject.toml`.
* Add dependencies:

  * `requests`
  * `pydantic`
  * `python-dotenv`
  * `typer`
  * `rich`
  * `sqlite-utils` or standard `sqlite3`
  * `pytest`

### Phase 2: OAuth

* Implement Strava OAuth flow.
* Save tokens locally.
* Auto-refresh expired tokens.
* Add `strava-ai auth`.

### Phase 3: Activity sync

* Implement activity list fetch.
* Store activities in SQLite.
* Add `strava-ai sync`.
* Add `strava-ai recent`.

### Phase 4: Weekly summary

* Implement weekly aggregation.
* Add `strava-ai week`.
* Compare current week with previous week.

### Phase 5: Analysis logic

* Add risk heuristics.
* Add hard/easy/long run classification.
* Add basic recommendations.

### Phase 6: Markdown reports

* Add `strava-ai report`.
* Save Markdown report locally.

### Phase 7: Streams

* Fetch streams for selected activities.
* Add HR drift and pace/HR comparison.

### Phase 8: MCP

* Add MCP server.
* Expose core tools.
* Configure Codex / Claude to use the MCP server.

## 17. Acceptance criteria

The project is successful when I can run:

```bash
strava-ai sync --days 30
strava-ai report --week 2026-W26
```

and get a useful Markdown report like:

```markdown
# Weekly Training Report: 2026-W26

## Summary

- Total distance: 58.4 km
- Runs: 5
- Longest run: 21.2 km
- Hard sessions: 2
- Elevation gain: 420 m

## Observations

The week had enough volume, but intensity density was slightly high.

## Risk signals

The long run was 36% of weekly volume, which is slightly concentrated.

## Recommendation

Keep next week around 55–60 km. Do only one hard workout and one long run. Keep the remaining runs easy.
```

## 18. Important constraints

* Keep tokens local.
* Do not commit private data.
* Do not make unnecessary API calls.
* Prefer deterministic analysis logic before asking the LLM to interpret.
* Keep CLI and MCP using the same core functions.
* Do not overfit recommendations from one week of data.
* Make missing data explicit.
* Keep the first version small.

