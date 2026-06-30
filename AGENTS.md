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
