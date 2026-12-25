"""Test that following the pick advice through a whole draft fills every starting spot."""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

import draft_cheat_sheet
import draft_helper
import setup

FLEXIBLE_SPOTS = {
    "UTIL": {"C", "1B", "2B", "3B", "SS", "LF", "CF", "RF", "OF"},
    "IF": {"C", "1B", "2B", "3B", "SS"},
    "MI": {"2B", "SS"},
    "CI": {"1B", "3B"},
    "OF": {"LF", "CF", "RF", "OF"},
    "P": {"SP", "RP"},
}


def _printed_by(function, *args) -> str:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        function(*args)
    return out.getvalue()


def _type(*words) -> str:
    """Run one draft_helper.py command as typed and return what it prints."""
    with mock.patch.object(sys, "argv", ["draft_helper.py", *map(str, words)]):
        return _printed_by(draft_helper.main)


def _open_spots() -> dict[str, int]:
    return {spot: int(count) for spot, count in re.findall(r"(\w+): .*\[(\d+) open\]", _type("roster"))}


class TestAdviceFitsRoster(unittest.TestCase):
    """Intent: no suggestion lacks an open roster spot, flexible spots count as needs, and once
    the picks left equal the empty starting spots every suggestion fills one. In practice drafts
    that followed the advice, 73 of 270 used to end with an empty starting spot.
    """

    def _draft(self, roster_preset: str, team_count: int, position: int, starters_first: int = 0, unlisted_round: int = 0) -> None:
        """Take the best starting pitchers for the first rounds, then every pick the advice names."""
        slots = setup.ROSTER_PRESETS[roster_preset]
        league = {
            "team_count": team_count,
            "roster_slots": slots,
            "scoring_format": "head-to-head-categories",
            "scoring_categories": setup.CATEGORY_PRESETS["standard_5x5"],
            "draft_type": "snake",
        }
        Path("config/league_config.json").write_text(json.dumps(league), encoding="utf-8")
        Path("config/derived_config.json").write_text(json.dumps(setup.derive_config(league)), encoding="utf-8")
        by_rank = {p["name"]: p["positions"] for p in json.loads(Path("data/ranked_players.json").read_text(encoding="utf-8"))}
        rounds = sum(count for spot, count in slots.items() if spot != "IL")

        def check(suggestions: list[tuple[str, str]], picks_left: int) -> None:
            spots = _open_spots()
            bench = spots.pop("BN", 0)
            for name, positions in suggestions:
                fills_starting_spot = any(
                    spot in positions.split("/") or FLEXIBLE_SPOTS.get(spot, set()) & set(positions.split("/"))
                    for spot in spots
                )
                self.assertTrue(
                    fills_starting_spot or (bench > 0 and picks_left > sum(spots.values())),
                    f"{name} ({positions}) suggested with {picks_left} picks left, bench {bench}, starting {spots}",
                )

        def rivals_pick(count: int) -> None:
            if count:
                names = list(by_rank)[:count]
                _type("pick", *names)
                for name in names:
                    del by_rank[name]

        _type("init", position)
        for round_number in range(1, rounds + 1):
            before_me = position - 1 if round_number % 2 else team_count - position
            picks_left = rounds - round_number + 1
            _type("round", round_number)
            rivals_pick(before_me)

            advice = re.findall(r">>> PICK: (.+?) \((.+?)\)", _type("rec"))
            self.assertEqual(len(advice), 1, f"no suggestion in round {round_number}")
            check(advice, picks_left)
            sheet = _printed_by(draft_cheat_sheet.generate_cheat_sheet, round_number)
            check(re.findall(r"(?:TARGET|SLIP \d)\s*: (.+?) \((.+?)\)", sheet), picks_left)

            if round_number == unlisted_round:
                with self.assertRaises(SystemExit):
                    _type("me", "Someone Not Listed")
            else:
                mine = advice[0][0]
                if round_number <= starters_first:
                    mine = next(name for name, positions in by_rank.items() if "SP" in positions)
                printed = _type("me", mine)
                del by_rank[mine]
                check(re.findall(r"^  \d\. (.+?) \((.+?)\)", printed, re.MULTILINE), picks_left - 1)
            rivals_pick(team_count - 1 - before_me)

        starting = {spot: count for spot, count in _open_spots().items() if spot != "BN"}
        self.assertEqual(starting, {}, "starting spots still empty after the draft")

    def test_following_the_advice_fills_every_starting_spot(self) -> None:
        self.addCleanup(os.chdir, os.getcwd())
        for draft in (
            {"roster_preset": "yahoo_standard", "team_count": 12, "position": 9},
            {"roster_preset": "espn_standard", "team_count": 12, "position": 5},
            # Seven starting pitchers fill SP, P and the bench before any hitter.
            {"roster_preset": "yahoo_standard", "team_count": 12, "position": 1, "starters_first": 7},
            # A pick of someone not on the list is never recorded, so only the round
            # shows that fewer picks are left.
            {"roster_preset": "yahoo_standard", "team_count": 12, "position": 1, "starters_first": 7, "unlisted_round": 4},
        ):
            with self.subTest(**draft), tempfile.TemporaryDirectory() as league_folder:
                os.chdir(league_folder)
                os.mkdir("config")
                os.mkdir("data")
                shutil.copy2(REPO_ROOT / "sample" / "ranked_players.json", "data")
                try:
                    self._draft(**draft)
                finally:
                    # Windows cannot delete the folder a program is working in.
                    os.chdir(REPO_ROOT)


if __name__ == "__main__":
    unittest.main()
