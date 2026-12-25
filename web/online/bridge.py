"""Answers the online sample page from inside the reader's browser.

The browser holds the saved draft, because the files here vanish with the page. So each
question brings the saved draft along, and each answer says what it is now.
"""

from __future__ import annotations

import json

from models.draft import LeagueFiles
from web.app import BoardApp

files = LeagueFiles.sample()
app = BoardApp(files)


def answer(question: str) -> str:
    asked = json.loads(question)
    _restore(asked["saved"])
    status, body = app.act(asked["request"]) if "request" in asked else (200, app.read())
    return json.dumps({"status": status, "body": body, "saved": _saved()})


def _saved() -> str | None:
    return files.state.read_text(encoding="utf-8") if files.state.exists() else None


def _restore(saved: str | None) -> None:
    if saved == _saved():
        return
    if saved is None:
        files.state.unlink()
        return
    files.state.parent.mkdir(exist_ok=True)
    files.state.write_text(saved, encoding="utf-8")
