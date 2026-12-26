# AGENTS.md

Instructions for AI coding agents working in this repository.

## What this is

A configurable fantasy baseball draft assistant for **snake drafts**. It uses only Python 3.9+ standard library modules, so nothing needs installing. It supports 8 to 30 teams, head-to-head or roto categories, and any roster layout. Auction, keeper and points leagues are not supported.

Two systems share the data:
1. The research pipeline (`research/`) builds `data/ranked_players.json`.
2. Draft day runs in the browser (`board.py`) or as typed commands (`draft_helper.py`). Both use one saved draft. `cli.py` is an older terminal screen with its own separate log.

Two occasional procedures live in docs, not here:
- First-time league setup: `docs/first-time-setup.md`
- Draft-screenshot handling: `docs/screenshot-workflow.md`

## Commands

```bash
python demo.py                          # Board on the invented sample draft (leaves your league files alone)
python setup.py                         # League configuration (writes gitignored config files only)
python setup.py --derive                # Regenerate derived config from the league config
python import_data.py --csv FILE --build   # Import a CSV and build ranked_players.json
python import_data.py --csv hitters.csv    # Merge hitters without erasing pitchers
python import_data.py --csv pitchers.csv   # Merge pitchers without erasing hitters
python import_data.py --rankings rankings.json
python research/build_rankings.py       # Generate ranked_players.json
python research/verify_rankings.py      # Validate it
python board.py [--league FOLDER]       # Draft-day board in the browser
python draft_cheat_sheet.py [gameplan --position 6]
python cli.py                           # Older terminal screen
python web/online/build.py              # Online sample page into build/online (gitignored)
```

Typed draft commands, for live drafts:

```bash
python draft_helper.py init 6                    # Set draft position
python draft_helper.py pick "Name1" "Name2"      # Record opponent picks in order
python draft_helper.py pick "Name" --unlisted    # Count a player who is not on the list
python draft_helper.py me "Name"                 # Record my pick
python draft_helper.py rec                       # Recommendation
python draft_helper.py status                    # Quick summary
python draft_helper.py resume                    # Full context for a new session
```

Tests:

```bash
python -m unittest discover -s tests -v
python -m unittest discover -s tests -p online_draft.py -v   # Plays a whole draft on the built page; needs Chrome and chromedriver
```

## Warnings

- **One owner for the saved draft.** `models/draft.py` decides whose pick it is, the exact order of every team's picks, undo, and `data/draft_state.json`. The board and `draft_helper.py` both go through it. Change draft rules there, never in a front end.
- **The board stays on this computer.** `web/server.py` serves the board only to this computer and refuses requests from other websites. `web/app.py`, `web/view.py` and `web/reasons.py` must not depend on it.
- **The page stays offline.** `web/static/` loads nothing from the internet. Add no external script, style or font.
- **Only `host.js` talks to the program.** `web/static/board.js` draws the page. `host.js` is its only route to the draft. The online sample page swaps in `web/online/host.js`, so keep anything that calls the program out of `board.js`.
- **The online sample has no threads, subprocesses or network.** In the browser, Python runs through Pyodide (`web/online/worker.js` and `bridge.py`), with the same `web/app.py`. The browser keeps the saved draft. So `agents/`, `models/`, `web/app.py`, `web/view.py` and `web/reasons.py` must work without threads, subprocesses or network.
- **Agents read league values from `DerivedConfig`.** Do not hardcode team counts, categories or slots. `Orchestrator` runs `RosterTrackerAgent`, `BoardManagerAgent` and `ValueAnalystAgent` in that order.
- **Setup writes only gitignored files.** `setup.py` writes `config/league_config.json` and `config/derived_config.json`. It must never change a tracked file, including this one.
- **Vendored CSS is frozen.** `web/static/vendor/basecoat/` matches upstream. Its README holds the version and checksum.
- **Restart draft sessions every 8 to 10 rounds.** Then run `resume` to restore context. All state persists to `data/draft_state.json`, and an open board shows each typed pick within a few seconds.
