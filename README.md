# Fantasy Baseball Draft Assistant

A configurable fantasy baseball draft assistant for **snake drafts**. It runs with Python 3.9 or later using only the standard library: no packages to install.

![The draft-day board on the invented sample league. It is your pick in round 5. The board names one player with three reasons and a Draft button, then two alternatives, with your team and category totals beside them.](docs/board.png)

*Every player in this picture is invented.*

## Try the Sample Draft

**In your browser, with nothing to install:** [open the sample draft](https://korabeland.github.io/fantasy-baseball-drafter/). It is the same board with the same advice, and it works on a phone. The first visit downloads about 6 MB. There is no account and no tracking, and your draft stays in your browser. It has the invented sample league only, so use the board on your computer to draft with your own players.

**On your computer:** from a fresh download, run one command:

```bash
python demo.py
```

This opens the draft-day board in your web browser, on a 12-team snake draft with **360 invented players** (222 hitters, 138 pitchers) across **12 invented teams**. Everything in `sample/` is fictional and zero full names match public 2025 or 2026 MLB player lists. Running the demo leaves your own league files untouched.

Press **Draft** to take the suggested player, then record what the other teams pick. Your sample draft is saved: close the program with Ctrl+C, run the command again, and carry on. **Start over** at the foot of the page begins a new one.

## Requirements

| Tool | Required | Install |
|------|----------|---------|
| Python 3.9+ | Yes | [python.org/downloads](https://python.org/downloads) |
| Claude Code | Optional | [claude.ai/code](https://claude.ai/code) |

No third-party Python packages are required.

## Use Your Own League

### 1. Configure your league

```bash
python setup.py
```

Setup asks for your team count, scoring categories, roster slots, and draft position. It saves settings only to `config/league_config.json` and `config/derived_config.json`, both ignored by Git, so tracked files stay clean.

### 2. Import your players

The sample spreadsheet is also the blank form:

```bash
cp sample/players.csv my_players.csv
# Replace the invented player rows with your own, then run:
python import_data.py --csv my_players.csv --build
```

That single command imports your players, creates the rankings and projections files in `data/raw/`, and builds `data/ranked_players.json`.

Spreadsheet columns:

```text
rank, name, team, positions, R, HR, RBI, SB, AVG, OBP, IP, GS, K, ERA, WHIP, SV, HLD, W
```

- Separate multiple positions with a slash, for example `2B/SS` or `LF/OF`.
- Decimals such as `98.7` or `185.2` are supported.
- Bad numeric rows stop the import and print the exact line number.
- Hitters and pitchers can arrive in separate CSV files without erasing each other:
  ```bash
  python import_data.py --csv hitters.csv
  python import_data.py --csv pitchers.csv
  python research/build_rankings.py
  ```

### 3. Verify rankings

```bash
python research/verify_rankings.py
```

### 4. Run your draft

```bash
python board.py
```

The board opens in your web browser. It works without internet, and it answers this computer only.

- **Your next pick** is the largest thing on the page, with three reasons and two alternatives. One click drafts a player for you.
- **Everyone else's picks** go in one at a time, in order. Type part of a name and press Enter, or click **Taken** beside the player. The turn and the round move forward by themselves.
- **Not on my list** counts a pick of a player you did not import, so the turn stays right.
- **Fix pick number** goes back to an earlier pick, changes one pick, or skips ahead when you missed some.
- **Undo last pick** takes back one pick at a time.
- **My team, category totals, open spots on every team, and positions running out** update after every pick.

The whole draft works with the mouse alone or the keyboard alone. Every pick is saved as you make it, so you can close the board and open it again.

**A league kept in another folder.** The folder needs the same `config/` and `data/` folders that setup and import create here:

```bash
python board.py --league /path/to/my-league
```

**Typed commands (for Claude Code or scripts).** These share one saved draft with the board, so a pick made in one shows in the other:

```bash
python draft_helper.py init 6                  # Your draft position
python draft_helper.py pick "First Player"     # Another team's pick
python draft_helper.py pick "New Guy" --unlisted   # A player who is not on your list
python draft_helper.py me "Second Player"      # Your pick
python draft_helper.py rec                     # Get pick recommendation
```

For a league kept in another folder, run them from inside that folder.

**Typed draft screen:** `python cli.py` is the older screen that runs in the terminal. It keeps its own separate record of the draft. `python cli.py --sample` opens it on the invented league.

**Round-by-round cheat sheet:**
```bash
python draft_cheat_sheet.py                       # All rounds
python draft_cheat_sheet.py gameplan --position 6 # Opening 4 rounds
```

## Supported League Formats

- **Draft type**: Snake drafts only (auction, keeper, and points leagues are not supported)
- **Scoring**: Head-to-Head Categories, Roto
- **Categories**: Standard 5x5, 6x6, QS, SV+H, OBP, or custom combinations
- **Roster**: Standard OF, LF/CF/RF, IF, MI, CI, UTIL, SP, RP, P, BN, IL

## Architecture

```text
sample/  -->  python demo.py (the board on an invented league, isolated from yours)
        -->  python web/online/build.py  -->  the same board as a web page, on GitHub Pages

setup.py  -->  config/league_config.json  -->  config/derived_config.json (gitignored)
                                                        |
my_players.csv  -->  import_data.py --csv ... --build  -->  data/ranked_players.json
                                                                      |
                                                   board.py (web page) / draft_helper.py
                                                       sharing data/draft_state.json
                                                                      |
                                                            Orchestrator (3 agents)
                                                                      |
                                                            Pick recommendation
```

## Tests

Run the test suite on macOS, Windows, or Linux with Python 3.9 or later:

```bash
python -m unittest discover -s tests -v
```

## Online Sample Page

The online page runs this project's own Python in the reader's browser, with [Pyodide](https://pyodide.org). Build it, then open <http://localhost:8000>:

```bash
python web/online/build.py                          # Writes build/online and downloads Pyodide once
python -m http.server --directory build/online
```

This test plays a whole draft on the built page and compares its advice with the board on your computer at every pick. It needs Chrome and a matching [chromedriver](https://googlechromelabs.github.io/chrome-for-testing/):

```bash
python -m unittest discover -s tests -p online_draft.py -v
```

GitHub builds, tests and publishes the page after each change to the main branch. To publish one from a fork, choose **GitHub Actions** as the source under **Settings > Pages**.

## Bundled Component

The board's buttons, boxes and tables use [Basecoat](https://basecoatui.com) 1.4.5 (MIT License). Its style file is included in `web/static/vendor/basecoat/`, with its license and checksum, so the board loads nothing from the internet.

The online page also carries Pyodide and Python, which are not part of this repository. Its own Licenses page names them.
