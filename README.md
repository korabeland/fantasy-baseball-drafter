# Fantasy Baseball Draft Assistant

A configurable fantasy baseball draft assistant for **snake drafts**. It runs with Python 3.9 or later using only the standard library: no packages to install.

## Try the Sample Draft

From a fresh download, run one command:

```bash
python demo.py
```

This opens a 12-team snake draft with **360 invented players** (222 hitters, 138 pitchers) across **12 invented teams**. Everything in `sample/` is fictional and zero full names match public 2025 or 2026 MLB player lists. Running the demo leaves your own league files in `config/` and `data/` untouched.

Inside the draft screen, try `board`, `rec`, `me`, `pick`, `status`, `roster`, `undo`, and `quit`.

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

**Interactive CLI:**
```bash
python cli.py
```

**Non-interactive helper (for Claude Code or scripts):**
```bash
python draft_helper.py init 6    # Your draft position
python draft_helper.py rec       # Get pick recommendation
```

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
sample/players.csv  -->  python demo.py (invented sample draft, isolated from your league)

setup.py  -->  config/league_config.json  -->  config/derived_config.json (gitignored)
                                                        |
my_players.csv  -->  import_data.py --csv ... --build  -->  data/ranked_players.json
                                                                      |
                                                            cli.py / draft_helper.py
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
