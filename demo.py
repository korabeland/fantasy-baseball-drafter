"""Open the draft-day board on the invented sample league with one command.

Uses only Python 3.9+ standard library modules and leaves your own league
files in config/ and data/ completely untouched.

Usage:
    python demo.py
    python demo.py --position 3
"""

from __future__ import annotations

import argparse
import sys

from board import add_server_options
from models.draft import Draft, LeagueFiles, SavedDraftError
from web.server import serve


def main() -> None:
    parser = argparse.ArgumentParser(description="Open the board on the invented sample league.")
    parser.add_argument("--position", type=int, help="Your pick in round 1, 1 to 12. A different one starts the sample draft again")
    add_server_options(parser)
    args = parser.parse_args()

    files = LeagueFiles.sample()
    if args.position is not None:
        try:
            position = Draft(files).position
        except SavedDraftError:
            position = None
        if position != args.position:
            draft = Draft(files, resume=False)
            try:
                draft.start(args.position)
            except ValueError as error:
                sys.exit(f"Error: {error}")
            draft.save()

    print("INVENTED SAMPLE DRAFT (12 teams, 360 fictional players)")
    print("Your own league files in config/ and data/ are untouched.")
    command = "python demo.py"
    try:
        serve(files, command, args.port, not args.no_browser)
    except OSError as error:
        sys.exit(f"The board could not start: {error}")


if __name__ == "__main__":
    main()
