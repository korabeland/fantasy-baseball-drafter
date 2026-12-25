"""Tests for the draft-day board, run through its real program and page address."""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from open_board import OpenBoard

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestDraftBoard(unittest.TestCase):
    """Intent: the board can be relied on during a draft. Picks and undos outlive the program,
    a pick of someone not on the list still moves the turn, and nobody else can read or change it.
    """

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.league = Path(temporary.name) / "my league"
        sample = REPO_ROOT / "sample"
        for folder, name in (("config", "league_config"), ("config", "derived_config"), ("data", "ranked_players")):
            (self.league / folder).mkdir(parents=True, exist_ok=True)
            shutil.copy2(sample / f"{name}.json", self.league / folder / f"{name}.json")
        ranked = json.loads((sample / "ranked_players.json").read_text(encoding="utf-8"))
        self.players = [{"name": player["name"], "team": player["team"]} for player in ranked]

    def _open(self) -> OpenBoard:
        return OpenBoard(REPO_ROOT / "board.py", "--league", str(self.league))

    def _run(self, script: str, *words: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        """Run one project CLI script in the league's folder."""
        env = {**os.environ, "PYTHONUTF8": "1"}
        return subprocess.run(
            [sys.executable, str(REPO_ROOT / script), *words],
            cwd=str(self.league), check=check, capture_output=True, text=True, encoding="utf-8", env=env, timeout=30,
        )

    def _type(self, *words: str) -> None:
        """Run one draft_helper.py command in the league's folder."""
        self._run("draft_helper.py", *words)

    def _names(self, board: dict) -> list[str]:
        return [pick["name"] for pick in board["log"]]

    def test_pick_and_undo_survive_a_restart(self) -> None:
        first, second = self.players[:2]
        with self._open() as board:
            board.click("record", pick=1, player=first)
            board.click("record", pick=2, player=second)

        with self._open() as board:
            self.assertEqual(self._names(board.board()), [first["name"], second["name"]])
            board.click("undo")

        with self._open() as board:
            shown = board.board()
            self.assertEqual(self._names(shown), [first["name"]])
            self.assertEqual(shown["turn"]["number"], 2)
            self.assertIn(second["name"], [player["name"] for player in shown["players"]])

    def test_unlisted_pick_moves_the_turn_on_the_page_and_when_typed(self) -> None:
        with self._open() as board:
            board.click("start", position=11)
            board.click("move", pick=12)
            shown = board.click("record", pick=12, unlisted={"name": "Not A Listed Player", "position": ""})
            # Team 12 picks last in round 1 and first in round 2.
            self.assertEqual((shown["turn"]["number"], shown["turn"]["round"], shown["turn"]["team"]), (13, 2, 12))

            self._type("pick", "--unlisted", "Another Unlisted Player")
            shown = board.board()
            self.assertEqual((shown["turn"]["number"], shown["turn"]["mine"]), (14, True))
            self.assertEqual(self._names(shown)[11:], ["Not A Listed Player", "Another Unlisted Player"])

    def test_the_page_can_load_every_file_it_names(self) -> None:
        """The program lists the files it serves by hand. The page stays blank when one is left out."""
        with self._open() as board:
            _, page = board.ask("GET", "/")
            named = re.findall(r'(?:src|href)="([^":#]+)"', page.decode("utf-8"))
            self.assertIn("board.js", named)
            for name in named:
                with self.subTest(name):
                    self.assertEqual(board.ask("GET", f"/{name}")[0], 200)

    def test_other_websites_and_computers_are_refused(self) -> None:
        with self._open() as board:
            before = board.board()
            pick = {"action": "record", "version": before["version"], "pick": 1, "player": self.players[0]}
            own = board.own_headers()
            for case, method, headers in (
                ("a form on another website", "POST", {**own, "Origin": "https://example.com", "Sec_Fetch_Site": "cross-site"}),
                ("an older browser on another website", "POST", {"Content_Type": "text/plain", "Origin": "https://example.com"}),
                ("a request that hides where it came from", "POST", {"Content_Type": "application/json"}),
                ("a website whose name points at this computer", "POST", {
                    **own, "Host": f"example.com:{board.port}", "Origin": f"http://example.com:{board.port}"}),
                ("the same website reading the draft", "GET", {"Host": f"example.com:{board.port}"}),
                ("another website reading the draft", "GET", {"Sec_Fetch_Site": "cross-site"}),
            ):
                with self.subTest(case):
                    status, body = board.ask(method, "/api/board", pick if method == "POST" else None, **headers)
                    self.assertEqual(status, 403)
                    self.assertNotIn(self.players[0]["name"].encode(), body)
            self.assertEqual(board.board(), before)

            address = _address_other_computers_use()
            if address:
                with self.subTest("another computer on the same network"), self.assertRaises(OSError):
                    socket.create_connection((address, board.port), timeout=3).close()

    def test_typed_commands_work_after_importing_a_new_player_list(self) -> None:
        """Intent: after importing a new player list that drops saved picks, init and every typed
        draft command keep working instead of stopping with a Python error.
        """
        old_rival_1, old_rival_2, old_mine = (p["name"] for p in self.players[:3])
        self._run("draft_helper.py", "init", "6")
        self._run("draft_helper.py", "pick", old_rival_1, old_rival_2)
        self._run("draft_helper.py", "me", old_mine)

        rows = ["rank,name,team,positions,R,HR,RBI,SB,AVG,OBP,IP,GS,K,ERA,WHIP,SV,HLD,W"]
        for i in range(1, 21):
            rows.append(f"{i},New Hitter {i},NWT,OF,85,25,80,10,0.275,0.345,,,,,,,,")
        for i in range(21, 31):
            rows.append(f"{i},New Pitcher {i},NWT,SP,,,,,,,180,30,190,3.40,1.15,0,0,12")
        csv_path = self.league / "new_players.csv"
        csv_path.write_text("\n".join(rows) + "\n", encoding="utf-8")
        self._run("import_data.py", "--csv", str(csv_path), "--build")

        for script, args in (
            ("draft_helper.py", ("status",)),
            ("draft_helper.py", ("roster",)),
            ("draft_helper.py", ("board",)),
            ("draft_helper.py", ("rec",)),
            ("draft_helper.py", ("resume",)),
            ("draft_helper.py", ("round", "2")),
            ("draft_helper.py", ("pick", "New Hitter 1")),
            ("draft_helper.py", ("me", "New Hitter 2")),
            ("draft_helper.py", ("undo", "1")),
            ("draft_cheat_sheet.py", ("1",)),
            ("draft_cheat_sheet.py", ("gameplan", "--position", "6")),
        ):
            with self.subTest(script=script, args=args):
                proc = self._run(script, *args)
                self.assertNotIn("Traceback", proc.stdout + proc.stderr)
                if script == "draft_helper.py" and args == ("rec",):
                    self.assertIn("New Hitter", proc.stdout)
                if script == "draft_helper.py" and args == ("resume",):
                    self.assertIn(f"{old_mine} (not on list)", proc.stdout)

        reset = self._run("draft_helper.py", "init", "6")
        self.assertIn("Players loaded: 30", reset.stdout)
        status = self._run("draft_helper.py", "status")
        self.assertIn("Picks: 0 total, 0 mine", status.stdout)

    def test_init_starts_over_and_typed_commands_explain_unreadable_saved_draft(self) -> None:
        """Intent: when data/draft_state.json cannot be read or does not fit the league, init
        still starts over and other typed commands explain what to do without a Python traceback.
        """
        state_path = self.league / "data" / "draft_state.json"
        for case, raw in (
            ("position past team count", json.dumps({"draft_position": 14, "current_round": 1, "picks": []})),
            ("missing picks list", json.dumps({"draft_position": 6, "current_round": 1})),
            ("damaged json", "{not json"),
        ):
            with self.subTest(case=case):
                state_path.write_text(raw, encoding="utf-8")
                for script, args in (
                    ("draft_helper.py", ("status",)),
                    ("draft_cheat_sheet.py", ("1",)),
                    ("draft_cheat_sheet.py", ("gameplan", "--position", "6")),
                ):
                    proc = self._run(script, *args, check=False)
                    self.assertNotEqual(proc.returncode, 0, f"{script} {args} unexpectedly succeeded")
                    self.assertNotIn("Traceback", proc.stdout + proc.stderr)
                    self.assertIn("draft_helper.py init <position>", proc.stdout)

                reset = self._run("draft_helper.py", "init", "6")
                self.assertIn("Draft initialized. Position: 6/12", reset.stdout)
                self._run("draft_helper.py", "status")
                self._run("draft_cheat_sheet.py", "1")


def _address_other_computers_use() -> str | None:
    """This computer's address on its network, or None when it is offline."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            # Nothing is sent. It only asks which address a message would leave from.
            probe.connect(("192.0.2.1", 9))
        except OSError:
            return None
        return probe.getsockname()[0]


if __name__ == "__main__":
    unittest.main()
