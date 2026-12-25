# Invented Sample League

Every player, team, projection, and league setting in this folder is **invented** for testing and demos. Zero real players or teams are included.

## What is here

- `players.csv` — 360 invented players (222 hitters, 138 pitchers) across 12 invented teams. **This file is also the blank form**: copy it, replace the player rows with your own, and run:
  ```bash
  python import_data.py --csv my_players.csv --build
  ```
- `teams.json` — the 12 invented team abbreviations and names.
- `league_config.json` — a 12-team snake draft sample league labeled as invented.
- `derived_config.json` — computed settings matching `league_config.json`.
- `ranked_players.json` — the pre-built sample pool that `python demo.py` opens on the draft-day board.
- `generate_sample.py` — the fixed-seed (`2027`) recipe that produces these files.

## Spreadsheet columns

`rank, name, team, positions, R, HR, RBI, SB, AVG, OBP, IP, GS, K, ERA, WHIP, SV, HLD, W`

- Separate multiple positions with a slash, for example `2B/SS` or `LF/OF`.
- Decimals (such as `98.7` or `185.2`) are accepted.
- Hitters and pitchers may be imported in separate CSV files without erasing each other.

## Regenerate and check for real-name clashes

```bash
python sample/generate_sample.py --check-mlb
```

This checks every generated name against the public 2025 and 2026 MLB player lists from `statsapi.mlb.com` at build time only. Those lists are not stored in the repository.
