"""Open the draft-day board for your own league in a web browser.

Usage:
    python board.py
    python board.py --league /path/to/another/league-folder
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from models.draft import LeagueFiles
from web.server import missing_files, serve


def add_server_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--port", type=int, help="Use this port instead of the usual one (0 picks a free one)")
    parser.add_argument("--no-browser", action="store_true", help="Print the address without opening it")


def main() -> None:
    parser = argparse.ArgumentParser(description="Open the draft-day board for your league.")
    parser.add_argument(
        "--league", default=".", metavar="FOLDER",
        help="Folder that holds the league's config and data folders (default: this one)",
    )
    add_server_options(parser)
    args = parser.parse_args()

    files = LeagueFiles.in_folder(Path(args.league).expanduser())
    missing = missing_files(files)
    if missing:
        print("This league is not ready yet. Missing:")
        for path in missing:
            print(f"  {path}")
        print("Follow 'Use Your Own League' in README.md, or try the invented sample: python demo.py")
        sys.exit(1)

    command = "python board.py" if args.league == "." else f'python board.py --league "{args.league}"'
    try:
        serve(files, command, args.port, not args.no_browser)
    except OSError as error:
        print(f"The board could not start: {error}")
        sys.exit(1)


if __name__ == "__main__":
    main()
