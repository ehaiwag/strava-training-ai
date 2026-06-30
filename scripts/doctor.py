"""Quick local setup check for Strava Training AI."""
from __future__ import annotations

import importlib
import sys


def main() -> int:
    modules = [
        "strava_training_ai",
        "strava_training_ai.cli",
        "strava_training_ai.auth",
        "strava_training_ai.database",
        "strava_training_ai.mcp_server",
    ]
    for name in modules:
        try:
            importlib.import_module(name)
        except Exception as exc:
            print(f"Import check failed for {name}: {exc}", file=sys.stderr)
            print(
                "\nTry reinstalling with:\n"
                "  uv sync --no-editable\n\n"
                "If you are running a command directly, use:\n"
                "  uv run --no-editable strava-ai --help",
                file=sys.stderr,
            )
            return 1

    print("Setup check passed. CLI modules import correctly.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
