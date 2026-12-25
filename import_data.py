"""Import player data from CSV or JSON rankings.

Supports the repository's sample/blank spreadsheet columns:
    rank, name, team, positions, R, HR, RBI, SB, AVG, OBP,
    IP, GS, K, ERA, WHIP, SV, HLD, W

Hitters and pitchers can arrive in separate CSV files without erasing each
other. Decimals such as 98.7 are accepted. Any bad numeric cell fails with
its 1-indexed file line number.

Usage:
    python import_data.py --csv my_players.csv --build   # Import and build ranked_players.json
    python import_data.py --csv hitters.csv              # Import/merge hitters
    python import_data.py --csv pitchers.csv             # Import/merge pitchers
    python import_data.py --rankings rankings.json       # Import JSON rankings
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path


OUTPUT_DIR = Path("data/raw")
PROJECTIONS_FILE = "fangraphs_projections.json"
RANKINGS_FILE = "yahoo_rankings.json"

HITTER_STATS = ("R", "HR", "RBI", "SB", "AVG", "OBP", "SLG", "OPS", "H", "TB", "BB")
PITCHER_STATS = ("IP", "GS", "K", "ERA", "WHIP", "SV", "HLD", "W")


def _col_map(headers: list[str]) -> dict[str, str]:
    """Map lowercased column names to their original header spelling."""
    return {h.strip().lower(): h for h in headers if h}


def _get_cell(row: dict[str, str], cols: dict[str, str], *candidates: str) -> str:
    for cand in candidates:
        header = cols.get(cand.lower())
        if header is not None:
            return (row.get(header) or "").strip()
    return ""


def _parse_number(raw: str, line_num: int, field_name: str) -> int | float:
    """Parse an integer or decimal value, reporting the file line number on failure."""
    text = raw.strip()
    if text == "":
        return 0
    try:
        value = float(text)
    except ValueError:
        raise ValueError(f"Line {line_num}: invalid number for {field_name}: '{text}'")
    if value.is_integer() and "." not in text and "e" not in text.lower():
        return int(text)
    return value


def _parse_positions(raw: str) -> list[str]:
    if not raw.strip():
        return []
    parts = [p.strip().upper() for p in raw.replace(",", "/").split("/")]
    return [p for p in parts if p]


def _is_pitcher_row(
    positions: list[str],
    ip: int | float,
    gs: int | float,
    era: int | float,
    whip: int | float,
    has_hitter_stats: bool,
) -> bool:
    if positions:
        if any(p in ("SP", "RP", "P") for p in positions):
            return True
        if any(p not in ("SP", "RP", "P") for p in positions):
            return False
    if gs > 0 or ip > 0 or era > 0 or whip > 0:
        return True
    return not has_hitter_stats and False


def detect_format(headers: list[str]) -> str:
    """Detect CSV format from column headers."""
    lowered = {h.strip().lower() for h in headers if h}
    if {"name", "team", "positions", "rank"}.issubset(lowered):
        return "standard"
    if {"name", "team", "hr", "rbi"}.issubset(lowered) or {"name", "team", "ip", "era"}.issubset(lowered):
        return "fangraphs"
    if {"player", "team", "adp", "avg"}.issubset(lowered):
        return "fantasypros"
    if {"player", "pos", "r", "hr"}.issubset(lowered):
        return "espn"
    return "generic"


def parse_projections_csv(filepath: Path) -> tuple[dict, list[dict]]:
    """Parse a projections CSV into (projections_dict, rankings_list).

    Accepts decimals, handles both combined and hitter/pitcher-only files, and
    names the 1-indexed file line number if any numeric cell is invalid.
    """
    hitters: list[dict] = []
    pitchers: list[dict] = []
    rankings: list[dict] = []

    with open(filepath, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        headers = reader.fieldnames or []
        cols = _col_map(headers)

        has_name = any(k in cols for k in ("name", "player", "playername"))
        if not has_name:
            raise ValueError(f"Could not find name column. Headers: {headers}")

        has_rank_or_pos = ("rank" in cols) or ("overall_rank" in cols) or ("positions" in cols) or ("pos" in cols)

        for line_num, row in enumerate(reader, start=2):
            name = _get_cell(row, cols, "name", "player", "playername")
            if not name:
                continue
            team = _get_cell(row, cols, "team", "tm")
            positions = _parse_positions(_get_cell(row, cols, "positions", "pos"))

            raw_rank = _get_cell(row, cols, "rank", "overall_rank")
            rank_val: int | None = None
            if raw_rank:
                parsed_rank = _parse_number(raw_rank, line_num, "rank")
                if not isinstance(parsed_rank, int) or parsed_rank <= 0:
                    raise ValueError(f"Line {line_num}: rank must be a positive integer: '{raw_rank}'")
                rank_val = parsed_rank

            raw_ip = _get_cell(row, cols, "IP")
            raw_gs = _get_cell(row, cols, "GS")
            raw_era = _get_cell(row, cols, "ERA")
            raw_whip = _get_cell(row, cols, "WHIP")
            ip_val = _parse_number(raw_ip, line_num, "IP") if raw_ip else 0
            gs_val = _parse_number(raw_gs, line_num, "GS") if raw_gs else 0
            era_val = _parse_number(raw_era, line_num, "ERA") if raw_era else 0
            whip_val = _parse_number(raw_whip, line_num, "WHIP") if raw_whip else 0

            has_hitter_stats = any(
                _get_cell(row, cols, stat) not in ("", "0", "0.0")
                for stat in ("R", "HR", "RBI", "SB", "AVG", "OBP")
            )

            is_pitcher = _is_pitcher_row(positions, ip_val, gs_val, era_val, whip_val, has_hitter_stats)

            if is_pitcher:
                pitcher: dict = {"name": name, "team": team}
                for stat in PITCHER_STATS:
                    if stat == "K":
                        raw = _get_cell(row, cols, "SO", "K")
                    else:
                        raw = _get_cell(row, cols, stat)
                    if raw != "":
                        pitcher[stat] = _parse_number(raw, line_num, stat)
                    elif stat in ("IP", "GS", "ERA", "WHIP") or (
                        stat in ("SV", "HLD") and stat.lower() in cols
                    ):
                        pitcher[stat] = 0
                pitchers.append(pitcher)
            else:
                hitter: dict = {"name": name, "team": team}
                for stat in HITTER_STATS:
                    raw = _get_cell(row, cols, stat)
                    if raw != "":
                        hitter[stat] = _parse_number(raw, line_num, stat)
                hitters.append(hitter)

            if has_rank_or_pos:
                entry = {
                    "name": name,
                    "team": team,
                    "positions": positions or (["SP"] if is_pitcher else ["OF"]),
                    "overall_rank": rank_val if rank_val is not None else len(rankings) + 1,
                }
                rankings.append(entry)

    projections = {
        "source": f"CSV import ({filepath.name})",
        "hitters": hitters,
        "pitchers": pitchers,
    }
    return projections, rankings


def parse_fangraphs_csv(filepath: Path) -> dict:
    """Backward-compatible wrapper returning the projections dict."""
    projections, _ = parse_projections_csv(filepath)
    return projections


def parse_generic_csv(filepath: Path) -> dict:
    """Backward-compatible wrapper returning the projections dict."""
    projections, _ = parse_projections_csv(filepath)
    return projections


def parse_rankings_json(filepath: Path) -> list[dict]:
    """Load rankings from JSON (expected format: list of {name, team, positions, overall_rank})."""
    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)


def _merge_by_name(existing: list[dict], incoming: list[dict]) -> list[dict]:
    """Merge player records by lowercased name, preserving untouched records."""
    merged = list(existing)
    index = {item.get("name", "").strip().lower(): i for i, item in enumerate(merged)}
    for item in incoming:
        key = item.get("name", "").strip().lower()
        if key in index:
            merged[index[key]] = item
        else:
            index[key] = len(merged)
            merged.append(item)
    return merged


def merge_and_save_projections(output_path: Path, incoming: dict) -> dict:
    """Merge incoming hitters/pitchers with existing projections on disk."""
    if output_path.exists():
        with open(output_path, "r", encoding="utf-8") as f:
            existing = json.load(f)
    else:
        existing = {"source": incoming.get("source", "CSV import"), "hitters": [], "pitchers": []}

    merged = {
        "source": incoming.get("source", existing.get("source", "CSV import")),
        "hitters": _merge_by_name(existing.get("hitters", []), incoming.get("hitters", [])),
        "pitchers": _merge_by_name(existing.get("pitchers", []), incoming.get("pitchers", [])),
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(merged, f, indent=2, ensure_ascii=False)
    return merged


def merge_and_save_rankings(output_path: Path, incoming: list[dict]) -> list[dict]:
    """Merge incoming rankings with existing rankings on disk."""
    if output_path.exists():
        with open(output_path, "r", encoding="utf-8") as f:
            existing = json.load(f)
    else:
        existing = []

    merged = _merge_by_name(existing, incoming)
    merged.sort(key=lambda r: r.get("overall_rank", 999999))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(merged, f, indent=2, ensure_ascii=False)
    return merged


def main() -> None:
    parser = argparse.ArgumentParser(description="Import player data")
    parser.add_argument("--csv", help="Path to CSV file with projections (or filled copy of sample/players.csv)")
    parser.add_argument("--rankings", help="Path to JSON rankings file")
    parser.add_argument(
        "--format",
        choices=["standard", "fangraphs", "fantasypros", "espn", "auto"],
        default="auto",
        help="CSV format (default: auto-detect)",
    )
    parser.add_argument(
        "--build",
        action="store_true",
        help="Also run research/build_rankings.py to generate data/ranked_players.json",
    )
    args = parser.parse_args()

    if not args.csv and not args.rankings:
        parser.print_help()
        sys.exit(1)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    if args.rankings:
        filepath = Path(args.rankings)
        if not filepath.exists():
            print(f"Error: File not found: {filepath}", file=sys.stderr)
            sys.exit(1)
        data = parse_rankings_json(filepath)
        output = OUTPUT_DIR / RANKINGS_FILE
        with open(output, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        print(f"Saved {len(data)} rankings to {output}")

    if args.csv:
        filepath = Path(args.csv)
        if not filepath.exists():
            print(f"Error: File not found: {filepath}", file=sys.stderr)
            sys.exit(1)

        if args.format == "auto":
            with open(filepath, "r", encoding="utf-8-sig", newline="") as f:
                reader = csv.DictReader(f)
                headers = reader.fieldnames or []
            fmt = detect_format(headers)
            print(f"Auto-detected format: {fmt}")

        try:
            projections, rankings = parse_projections_csv(filepath)
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            sys.exit(1)

        proj_out = OUTPUT_DIR / PROJECTIONS_FILE
        merged = merge_and_save_projections(proj_out, projections)
        print(
            f"Saved {len(merged['hitters'])} hitters and {len(merged['pitchers'])} pitchers to {proj_out}"
        )

        if rankings:
            rank_out = OUTPUT_DIR / RANKINGS_FILE
            merged_ranks = merge_and_save_rankings(rank_out, rankings)
            print(f"Saved {len(merged_ranks)} rankings to {rank_out}")

    if args.build:
        from research.build_rankings import build_rankings
        build_rankings()


if __name__ == "__main__":
    main()
