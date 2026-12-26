"""Tests for Piece 1: sample draft demo, CSV import, setup isolation, and verification.

Uses only the Python standard library (unittest) so tests run on Python 3.9+
across macOS, Windows, and Linux without installing third-party packages.
"""

from __future__ import annotations

import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from open_board import OpenBoard

REPO_ROOT = Path(__file__).resolve().parent.parent


def _run(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    return subprocess.run(
        [sys.executable] + args,
        cwd=str(cwd),
        text=True,
        capture_output=True,
        env=env,
        timeout=30,
    )


def _copy_repo_for_fresh_test(dst: Path) -> Path:
    """Copy tracked-style source files into a temporary directory."""
    target = dst / "repo"
    shutil.copytree(
        REPO_ROOT,
        target,
        ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc", ".claude", "*draft_state.json"),
    )
    return target


class TestDemoFromFreshCopy(unittest.TestCase):
    """Intent: a fresh download opens a sample draft with one command without touching user league files."""

    def test_demo_runs_and_leaves_own_league_untouched(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fresh = _copy_repo_for_fresh_test(Path(tmp))
            demo_script = fresh / "demo.py"
            self.assertTrue(demo_script.exists(), "demo.py does not exist yet")

            # Seed fake personal league files to prove demo does not overwrite them.
            config_dir = fresh / "config"
            data_dir = fresh / "data"
            config_dir.mkdir(exist_ok=True)
            data_dir.mkdir(exist_ok=True)
            personal_league = {"team_count": 8, "league_name": "My Private League"}
            personal_state = {"draft_position": 2, "current_round": 3, "picks": []}
            (config_dir / "league_config.json").write_text(json.dumps(personal_league), encoding="utf-8")
            (data_dir / "draft_state.json").write_text(json.dumps(personal_state), encoding="utf-8")

            with OpenBoard(demo_script) as demo:
                self.assertIn("invented", demo.printed.lower())
                page = demo.ask("GET", "/")[1].decode("utf-8")
                # Everything the page loads comes with the download, so it works without internet.
                for file in re.findall(r'(?:src|href)="([^#"]+)"', page):
                    if not file.startswith("data:"):
                        self.assertEqual(demo.ask("GET", f"/{file}")[0], 200, file)
                shown = demo.board()
                self.assertTrue(shown["invented"], "the page would not say that its players are invented")
                shown = demo.click("record", pick=1, player=shown["players"][0])
                self.assertEqual(shown["turn"]["number"], 2)

            # Personal league files must be untouched.
            self.assertEqual(
                json.loads((config_dir / "league_config.json").read_text(encoding="utf-8")),
                personal_league,
            )
            self.assertEqual(
                json.loads((data_dir / "draft_state.json").read_text(encoding="utf-8")),
                personal_state,
            )


class TestCsvImport(unittest.TestCase):
    """Intent: separate hitter/pitcher files merge, decimals work, bad rows name their line, blank form builds rankings."""

    def test_pitchers_do_not_erase_hitters(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = _copy_repo_for_fresh_test(Path(tmp))
            hitters_csv = work / "hitters.csv"
            pitchers_csv = work / "pitchers.csv"

            hitters_csv.write_text(
                "Name,Team,R,HR,RBI,SB,AVG,ERA\n"
                "Arlo Abernethy,HBR,90,28,85,12,0.275,\n",
                encoding="utf-8",
            )
            pitchers_csv.write_text(
                "Name,Team,IP,GS,SO,ERA,WHIP,SV,W,HR,RBI\n"
                "Bram Banning,PIN,185.2,31,210,3.15,1.08,0,14,,\n",
                encoding="utf-8",
            )

            p1 = _run(["import_data.py", "--csv", str(hitters_csv)], cwd=work)
            self.assertEqual(p1.returncode, 0, f"stdout={p1.stdout}\nstderr={p1.stderr}")

            p2 = _run(["import_data.py", "--csv", str(pitchers_csv)], cwd=work)
            self.assertEqual(p2.returncode, 0, f"stdout={p2.stdout}\nstderr={p2.stderr}")

            out = json.loads((work / "data" / "raw" / "fangraphs_projections.json").read_text(encoding="utf-8"))
            hitter_names = [h["name"] for h in out["hitters"]]
            pitcher_names = [p["name"] for p in out["pitchers"]]
            self.assertIn("Arlo Abernethy", hitter_names)
            self.assertIn("Bram Banning", pitcher_names)

    def test_decimals_import(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = _copy_repo_for_fresh_test(Path(tmp))
            csv_path = work / "decimals.csv"
            csv_path.write_text(
                "Name,Team,R,HR,RBI,SB,AVG,OBP,IP,GS,SO,ERA,WHIP,SV,HLD,W\n"
                "Cedric Calloway,MES,98.7,31.4,92.2,14.5,0.281,0.362,0,0,0,0,0,0,0,0\n"
                "Dario Drummond,RIV,0,0,0,0,0,0,182.5,30.2,199.4,3.22,1.11,0.5,0.2,13.6\n",
                encoding="utf-8",
            )

            proc = _run(["import_data.py", "--csv", str(csv_path)], cwd=work)
            self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")

            out = json.loads((work / "data" / "raw" / "fangraphs_projections.json").read_text(encoding="utf-8"))
            self.assertEqual(len(out["hitters"]), 1)
            self.assertEqual(out["hitters"][0]["R"], 98.7)
            self.assertEqual(len(out["pitchers"]), 1)
            self.assertEqual(out["pitchers"][0]["IP"], 182.5)
            self.assertEqual(out["pitchers"][0]["GS"], 30.2)

    def test_bad_row_names_line_number(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = _copy_repo_for_fresh_test(Path(tmp))
            csv_path = work / "bad.csv"
            csv_path.write_text(
                "rank,name,team,positions,R,HR,RBI,SB,AVG,OBP,IP,GS,K,ERA,WHIP,SV,HLD,W\n"
                "1,Arlo Abernethy,HBR,OF,85,24,78,10,0.270,0.340,,,,,,,,\n"
                "2,Bram Banning,PIN,1B,notanumber,22,70,5,0.260,0.330,,,,,,,,\n",
                encoding="utf-8",
            )

            proc = _run(["import_data.py", "--csv", str(csv_path)], cwd=work)
            self.assertNotEqual(proc.returncode, 0, "Expected non-zero exit code on bad row")
            combined = (proc.stdout + proc.stderr).lower()
            self.assertIn("line 3", combined, f"Expected 'line 3' in output: {combined}")

    def test_sample_spreadsheet_builds_ranked_players_in_one_command(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = _copy_repo_for_fresh_test(Path(tmp))
            sample_csv = work / "sample" / "players.csv"
            self.assertTrue(sample_csv.exists(), "sample/players.csv does not exist yet")

            # Use the sample league config so build_rankings has a config in config/.
            (work / "config").mkdir(exist_ok=True)
            shutil.copy2(work / "sample" / "league_config.json", work / "config" / "league_config.json")
            shutil.copy2(work / "sample" / "derived_config.json", work / "config" / "derived_config.json")

            proc = _run(["import_data.py", "--csv", str(sample_csv), "--build"], cwd=work)
            self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")

            ranked_path = work / "data" / "ranked_players.json"
            self.assertTrue(ranked_path.exists(), "Expected data/ranked_players.json to be created")
            ranked = json.loads(ranked_path.read_text(encoding="utf-8"))
            self.assertEqual(len(ranked), 360)

            # Every imported reliever in an SV+H league gets the combined SV + HLD total the advice reads.
            with open(sample_csv, "r", encoding="utf-8", newline="") as f:
                expected_rp = {
                    row["name"]: (int(row["SV"]), int(row["HLD"]))
                    for row in csv.DictReader(f)
                    if "RP" in row["positions"].split("/")
                }
            self.assertEqual(len(expected_rp), 54)
            by_name = {p["name"]: p for p in ranked}
            for name, (sv, hld) in expected_rp.items():
                stats = by_name[name]["projected_stats"]
                self.assertEqual(stats.get("proj_SV"), sv, name)
                self.assertEqual(stats.get("proj_HLD"), hld, name)
                self.assertEqual(stats.get("proj_SVH"), sv + hld, name)
            for p in ranked:
                if "RP" not in p["positions"]:
                    self.assertNotIn("proj_SVH", p["projected_stats"], p["name"])

            check_advice = (
                "from pathlib import Path\n"
                "from models.draft import Draft, LeagueFiles\n"
                "from web.view import board_facts\n"
                "draft = Draft(LeagueFiles.in_folder(Path('.')), resume=False)\n"
                "draft.start(6)\n"
                "rp = draft.board.find_player('Abel Underhill')\n"
                "draft.record_for(rp, mine=True)\n"
                "facts = board_facts(draft)\n"
                "svh = next(c for c in facts['categories'] if c['name'] == 'Saves and holds')\n"
                "assert svh['total'] == '42', svh\n"
                "next_rp = next(p for p in facts['players'] if p['name'] == 'Dashiell Cantrelle')\n"
                "assert {'name': 'SV+H', 'value': '42'} in next_rp['stats'], next_rp['stats']\n"
            )
            advice_proc = _run(["-c", check_advice], cwd=work)
            self.assertEqual(advice_proc.returncode, 0, f"stdout={advice_proc.stdout}\nstderr={advice_proc.stderr}")

    def test_svh_import_handles_decimals_blanks_overrides_tags_and_sv_only_leagues(self) -> None:
        """CSV import in SV+H leagues must preserve proj_SVH for category balance and setup-man tags."""
        csv_body = (
            "rank,name,team,positions,R,HR,RBI,SB,AVG,OBP,IP,GS,K,ERA,WHIP,SV,HLD,W\n"
            "1,Abel Closer,HBR,RP,,,,,,,65.0,0,82,2.70,1.02,28.4,2.2,4\n"
            "2,Bram Setup,PIN,RP,,,,,,,60.0,0,75,2.90,1.05,,25,5\n"
            "3,Cal Middle,MES,RP,,,,,,,55.0,0,50,3.80,1.22,,,3\n"
            "4,Dario Swing,RIV,SP/RP,,,,,,,120.0,15,115,3.60,1.18,2,10,8\n"
            "5,Elio Starter,CAP,SP,,,,,,,190.0,32,210,3.10,1.06,0,0,15\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            work = _copy_repo_for_fresh_test(Path(tmp))
            (work / "config").mkdir(exist_ok=True)
            shutil.copy2(work / "sample" / "league_config.json", work / "config" / "league_config.json")
            shutil.copy2(work / "sample" / "derived_config.json", work / "config" / "derived_config.json")
            csv_path = work / "relievers.csv"
            csv_path.write_text(csv_body, encoding="utf-8")
            (work / "research" / "strategic_adjustments.json").write_text(
                json.dumps({"boost_config": {}, "rank_adjustments": {}, "player_flags": {}, "positional_cliffs": {}}),
                encoding="utf-8",
            )

            proc = _run(["import_data.py", "--csv", str(csv_path), "--build"], cwd=work)
            self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
            by_name = {p["name"]: p for p in json.loads((work / "data" / "ranked_players.json").read_text(encoding="utf-8"))}

            self.assertEqual(by_name["Abel Closer"]["projected_stats"]["proj_SVH"], 30.6)
            self.assertEqual(by_name["Bram Setup"]["projected_stats"]["proj_SV"], 0)
            self.assertEqual(by_name["Bram Setup"]["projected_stats"]["proj_HLD"], 25)
            self.assertEqual(by_name["Bram Setup"]["projected_stats"]["proj_SVH"], 25)
            self.assertIn("SVH_value", by_name["Bram Setup"]["projected_stats"].get("category_tags", []))
            self.assertEqual(by_name["Cal Middle"]["projected_stats"]["proj_SVH"], 0)
            self.assertEqual(by_name["Dario Swing"]["projected_stats"]["proj_SVH"], 12)
            self.assertIn("proj_QS", by_name["Dario Swing"]["projected_stats"])
            self.assertNotIn("proj_SVH", by_name["Elio Starter"]["projected_stats"])

            # Explicit svh_relievers.json still overrides a matched reliever without erasing others.
            (work / "data" / "raw" / "svh_relievers.json").write_text(
                json.dumps([{"name": "Abel Closer", "proj_sv": 31, "proj_hld": 4, "proj_svh": 35, "notes": "Closer"}]),
                encoding="utf-8",
            )
            rebuild = _run(["research/build_rankings.py"], cwd=work)
            self.assertEqual(rebuild.returncode, 0, f"stdout={rebuild.stdout}\nstderr={rebuild.stderr}")
            by_name = {p["name"]: p for p in json.loads((work / "data" / "ranked_players.json").read_text(encoding="utf-8"))}
            self.assertEqual(by_name["Abel Closer"]["projected_stats"]["proj_SVH"], 35)
            self.assertEqual(by_name["Abel Closer"]["notes"], "Closer")
            self.assertEqual(by_name["Bram Setup"]["projected_stats"]["proj_SVH"], 25)

            # A league that scores SV only (not SV+H) must not attach proj_SVH.
            (work / "data" / "raw" / "svh_relievers.json").unlink()
            sv_only = json.loads((work / "config" / "league_config.json").read_text(encoding="utf-8"))
            sv_only["scoring_categories"]["pitching"] = ["W", "K", "ERA", "WHIP", "SV"]
            (work / "config" / "league_config.json").write_text(json.dumps(sv_only), encoding="utf-8")
            self.assertEqual(_run(["setup.py", "--derive"], cwd=work).returncode, 0)
            self.assertEqual(_run(["research/build_rankings.py"], cwd=work).returncode, 0)
            by_name = {p["name"]: p for p in json.loads((work / "data" / "ranked_players.json").read_text(encoding="utf-8"))}
            for name in ("Abel Closer", "Bram Setup", "Cal Middle", "Dario Swing", "Elio Starter"):
                self.assertNotIn("proj_SVH", by_name[name]["projected_stats"], name)


class TestSetupIsolation(unittest.TestCase):
    """Intent: setup writes league settings only to gitignored config files, never to the tracked AGENTS.md."""

    def test_setup_does_not_modify_agents_md(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = _copy_repo_for_fresh_test(Path(tmp))
            agents_md = work / "AGENTS.md"
            before = agents_md.read_text(encoding="utf-8")

            script = (
                "import pathlib, setup\n"
                "cfg = {\n"
                "  'team_count': 12,\n"
                "  'roster_slots': {'C': 1, '1B': 1, 'OF': 3, 'SP': 2, 'RP': 2, 'BN': 3},\n"
                "  'scoring_format': 'head-to-head-categories',\n"
                "  'scoring_categories': {'batting': ['R','HR','RBI','SB','AVG'], 'pitching': ['W','K','ERA','WHIP','SV']},\n"
                "  'draft_type': 'snake',\n"
                "}\n"
                "setup.save_config(cfg, pathlib.Path('config/league_config.json'))\n"
                "setup.save_config(setup.derive_config(cfg), pathlib.Path('config/derived_config.json'))\n"
            )
            proc = _run(["-c", script], cwd=work)
            self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
            self.assertTrue((work / "config" / "derived_config.json").exists())
            after = agents_md.read_text(encoding="utf-8")
            self.assertEqual(before, after, "setup.py modified tracked AGENTS.md")


class TestSampleFolderAndVerify(unittest.TestCase):
    """Intent: sample folder holds 360 invented players (222 hitters, 138 pitchers), 12 teams, and verifies with 0 warnings."""

    def test_sample_contents_and_verify_no_false_warnings(self) -> None:
        sample_dir = REPO_ROOT / "sample"
        self.assertTrue(sample_dir.is_dir(), "sample/ directory missing")

        teams = json.loads((sample_dir / "teams.json").read_text(encoding="utf-8"))
        self.assertEqual(len(teams["teams"]), 12)

        players = json.loads((sample_dir / "ranked_players.json").read_text(encoding="utf-8"))
        self.assertEqual(len(players), 360)
        hitters = [p for p in players if any(pos not in ("SP", "RP", "P") for pos in p["positions"])]
        pitchers = [p for p in players if any(pos in ("SP", "RP", "P") for pos in p["positions"])]
        self.assertEqual(len(hitters), 222)
        self.assertEqual(len(pitchers), 138)

        with tempfile.TemporaryDirectory() as tmp:
            work = _copy_repo_for_fresh_test(Path(tmp))
            (work / "config").mkdir(exist_ok=True)
            (work / "data").mkdir(exist_ok=True)
            shutil.copy2(work / "sample" / "league_config.json", work / "config" / "league_config.json")
            shutil.copy2(work / "sample" / "derived_config.json", work / "config" / "derived_config.json")
            shutil.copy2(work / "sample" / "ranked_players.json", work / "data" / "ranked_players.json")

            proc = _run(["research/verify_rankings.py"], cwd=work)
            self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
            self.assertIn("RESULT: PASS (0 warnings)", proc.stdout)


if __name__ == "__main__":
    unittest.main()
