"""Plays the online sample page in a real browser, on a phone-sized screen, from the built files.

Not found by the plain test command, because it needs Chrome with a matching chromedriver:
    python web/online/build.py
    python -m unittest discover -s tests -p online_draft.py -v
"""

from __future__ import annotations

import dataclasses
import functools
import http.client
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from models.draft import LeagueFiles
from web.app import BoardApp

BUILT = REPO_ROOT / "build" / "online"
# GitHub Pages serves a project from a folder like this one, never from the top of its site.
FOLDER = "/fantasy-baseball-drafter/"
PHONE = {"width": 360, "height": 740, "pixelRatio": 2.0, "touch": True}


class TestOnlineDraft(unittest.TestCase):
    """Intent: anyone can try the sample draft on a public page, on a phone. It gives the same
    advice as the board on a computer, uses invented players only and says so, needs nothing from
    another website, keeps the draft through a reload, and shows that its first download is under way.
    """

    def setUp(self) -> None:
        self.assertTrue((BUILT / "index.html").exists(), "Run python web/online/build.py first.")
        self.site = Site()
        self.addCleanup(self.site.close)
        self.phone = Phone()
        self.addCleanup(self.phone.close)

    def test_a_whole_draft_with_the_same_advice_as_on_a_computer(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        computer = BoardApp(dataclasses.replace(LeagueFiles.sample(), state=Path(temporary.name) / "draft.json"))
        board = computer.read()
        phone = self.phone

        self.site.waiting.clear()
        phone.open(self.site.address)
        phone.wait_for("main", "Loading the sample draft")
        self.assertIn("None of its players are real.", phone.text("main"))
        self.site.waiting.set()

        for number in range(1, 313):
            turn = board["turn"]
            phone.wait_for("#turn-where", f"Round {turn['round']}, pick {number}")
            self.assertEqual(phone.advice(), _advice(board), f"The advice at pick {number}")
            if number in (1, 150):
                self.assertIn("All 360 players are invented.", phone.text("#invented"))
                self.assertLessEqual(phone.run("return document.documentElement.scrollWidth"), PHONE["width"])
            if number == 150:
                picked = phone.text("#teams") + phone.text("#round")
                phone.open(self.site.address)
                phone.wait_for("#turn-where", f"pick {number}")
                self.assertEqual(phone.text("#teams") + phone.text("#round"), picked)

            # My team follows the advice. Every other team takes the best ranked player left.
            button = "#take-0" if turn["mine"] and board["advice"]["picks"] else "#players tr:first-child button"
            name, team = phone.click(button).split("|")
            # The page ignores the second tap of a double tap. A tap elsewhere keeps the next pick's tap a single one.
            phone.click("#roster-title")
            status, answer = computer.act({
                "action": "record", "version": board["version"], "pick": number, "player": {"name": name, "team": team},
            })
            self.assertEqual(status, 200, answer)
            board = answer["board"]

        phone.wait_for("#turn-who", "Draft finished")
        self.assertEqual(phone.text("#roster-title"), "My team, 26 of 26")
        self.assertEqual(phone.complaints(), [])

    def test_a_download_that_fails_can_be_tried_again(self) -> None:
        """Python for the browser never says that its own download failed. It waits forever."""
        self.site.missing = "pyodide.asm.wasm"
        self.phone.open(self.site.address)
        self.phone.wait_for("main", "The board did not load")

        self.site.missing = None
        self.phone.click("main .start button")
        self.phone.wait_for("#turn-where", "Round 1, pick 1")


def _advice(board: dict) -> list[str]:
    """What the page should say about each suggested player, in order."""
    said = []
    for place, player in enumerate(board["advice"]["picks"]):
        said += [player["name"], *(player["reasons"] if place == 0 else [" ".join(player["reasons"][:2])])]
    return said


class Site:
    """Serves the built page the way GitHub Pages does."""

    def __init__(self) -> None:
        self.missing: str | None = None
        self.waiting = threading.Event()
        self.waiting.set()
        site = self

        class Handler(http.server.SimpleHTTPRequestHandler):
            def do_GET(self) -> None:
                name = self.path.rpartition("/")[2]
                if not self.path.startswith(FOLDER) or name == site.missing:
                    self.send_error(404)
                    return
                self.path = "/" + self.path[len(FOLDER):]
                if name == "board.zip":
                    site.waiting.wait(30)
                super().do_GET()

            def log_message(self, *said) -> None:
                pass

        self._server = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(Handler, directory=str(BUILT)))
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        self.address = f"http://127.0.0.1:{self._server.server_port}{FOLDER}"

    def close(self) -> None:
        self.waiting.set()
        self._server.shutdown()
        self._server.server_close()


class Phone:
    """Chrome with a phone's screen and touch, driven through chromedriver."""

    def __init__(self) -> None:
        folder = os.environ.get("CHROMEWEBDRIVER")
        program = shutil.which("chromedriver", path=folder) or shutil.which("chromedriver")
        if not program:
            raise AssertionError("This test drives Chrome. Put a matching chromedriver on the PATH.")
        self._driver = subprocess.Popen(
            [program, "--port=0"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8")
        started = next(filter(None, (re.search(r"successfully on port (\d+)", line) for line in self._driver.stdout)))
        self._connection = http.client.HTTPConnection("127.0.0.1", int(started[1]), timeout=60)
        self._session = ""
        options = {
            "args": ["--headless=new", "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1"],
            "mobileEmulation": {"deviceMetrics": PHONE},
        }
        wanted = {"browserName": "chrome", "goog:chromeOptions": options, "goog:loggingPrefs": {"browser": "ALL"}}
        made = self._ask("POST", "/session", {"capabilities": {"alwaysMatch": wanted}})
        self._session = f"/session/{made['sessionId']}"

    def close(self) -> None:
        if self._session:
            self._ask("DELETE", self._session)
        self._connection.close()
        self._driver.terminate()
        self._driver.wait(timeout=10)
        self._driver.stdout.close()

    def _ask(self, method: str, path: str, body: dict | None = None):
        self._connection.request(method, path, json.dumps(body) if body is not None else None)
        value = json.loads(self._connection.getresponse().read())["value"]
        if isinstance(value, dict) and "error" in value:
            raise AssertionError(f"{value['error']}: {value['message']}")
        return value

    def run(self, script: str, *given):
        return self._ask("POST", f"{self._session}/execute/sync", {"script": script, "args": list(given)})

    def open(self, address: str) -> None:
        self._ask("POST", f"{self._session}/url", {"url": address})

    def text(self, where: str) -> str:
        """The text a reader sees there. Hidden text does not count."""
        return self.run("""
            const found = document.querySelector(arguments[0]);
            return found.checkVisibility() ? found.innerText.trim() : ''""", where)

    def advice(self) -> list[str]:
        return self.run("""
            return [...document.querySelectorAll('.best h2, .best li, .others h3, .others p')].map((said) =>
                (said.matches('h3') ? said.firstChild : said).textContent.trim())""")

    def wait_for(self, where: str, text: str) -> None:
        end = time.monotonic() + 30
        while text not in self.text(where):
            if time.monotonic() > end:
                raise AssertionError(f"Waited for “{text}”. The page says:\n{self.text('body')}")
            time.sleep(0.01)

    def click(self, where: str) -> str | None:
        """Tap the middle of what is shown there, and return the player it takes, if it takes one."""
        found = self._ask("POST", f"{self._session}/element", {"using": "css selector", "value": where})
        takes = self.run("return arguments[0].dataset.take", found)
        self._ask("POST", f"{self._session}/element/{next(iter(found.values()))}/click", {})
        return takes

    def complaints(self) -> list[str]:
        """What the browser logged: errors, and anything the page asked of another website."""
        return [entry["message"] for entry in self._ask("POST", f"{self._session}/se/log", {"type": "browser"})]


if __name__ == "__main__":
    unittest.main()
