"""Launch a draft using the invented sample league with one command.

Uses only Python 3.9+ standard library modules and leaves your own league
files in config/ and data/ completely untouched.

Usage:
    python demo.py
    python demo.py --position 3
"""

from __future__ import annotations

import argparse
from pathlib import Path

from cli import SAMPLE_DIR, SAMPLE_LOG_PATH, run_cli


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the invented sample fantasy baseball draft.")
    parser.add_argument("--position", type=int, default=None, help="Draft position (1-12, default: 6)")
    args = parser.parse_args()

    run_cli(
        config_path=SAMPLE_DIR / "league_config.json",
        derived_config_path=SAMPLE_DIR / "derived_config.json",
        players_path=SAMPLE_DIR / "ranked_players.json",
        draft_log_path=SAMPLE_LOG_PATH,
        draft_position=args.position,
        banner=(
            "INVENTED SAMPLE DRAFT (12 teams, 360 fictional players)\n"
            "Your own league files in config/ and data/ are untouched."
        ),
    )


if __name__ == "__main__":
    main()
