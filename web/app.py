"""What the board page can ask for, and what each click does to the saved draft."""

from __future__ import annotations

import hashlib

from models.draft import Draft, LeagueFiles, SavedDraftError
from models.player import DraftPick, Player

from .view import board_facts

CHANGED = "The draft changed since this page last looked. Check the board, then try again."
LONGEST_NAME = 80


class BoardApp:
    """Answers the page. The league's files are read afresh each time, because the typed
    commands may have changed them since the last click."""

    def __init__(self, files: LeagueFiles, restart_command: str = ""):
        self.files = files
        self.restart_command = restart_command

    def version(self) -> str:
        """Changes whenever anything the page shows could have changed."""
        digest = hashlib.sha256()
        for path in (self.files.config, self.files.derived, self.files.players):
            digest.update(str(path.stat().st_mtime_ns).encode())
        if self.files.state.exists():
            digest.update(self.files.state.read_bytes())
        return digest.hexdigest()[:20]

    def read(self) -> dict:
        version = self.version()
        try:
            facts = board_facts(Draft(self.files))
        except SavedDraftError as error:
            unread = Draft(self.files, resume=False)
            facts = {
                "phase": "broken",
                "message": str(error),
                "invented": self.files.invented,
                "teamCount": unread.team_count,
                "position": unread.position,
                "recorded": 0,
            }
        return {**facts, "version": version, "restart": self.restart_command}

    def act(self, request: dict) -> tuple[int, dict]:
        """Do one thing to the draft. Returns an HTTP status and what the page should show."""
        actions = {"record": self._record, "undo": self._undo, "move": self._move, "start": self._start}
        action = actions.get(request.get("action"))
        if action is None:
            return 400, {"error": "The board does not know that action."}
        if request.get("version") != self.version():
            return 409, {"error": CHANGED, "board": self.read()}
        try:
            draft = Draft(self.files, resume=request["action"] != "start")
            said = action(draft, request)
        except (KeyError, TypeError):
            return 400, {"error": "The board did not understand that."}
        except ValueError as error:
            return 422, {"error": str(error), "board": self.read()}
        draft.save()
        return 200, {"said": said, "board": self.read()}

    def _record(self, draft: Draft, request: dict) -> str:
        pick = draft.record(int(request["pick"]), self._chosen(draft, request))
        return f"Pick {pick.pick_number}: {_who(draft, pick)} took {pick.player.name}."

    def _chosen(self, draft: Draft, request: dict) -> Player:
        if "unlisted" in request:
            name, position = str(request["unlisted"]["name"]), request["unlisted"].get("position")
            if len(name) > LONGEST_NAME:
                raise ValueError(f"A name can have up to {LONGEST_NAME} letters.")
            if position and position not in draft.derived.tracked_positions:
                raise ValueError(f"This league has no position {position}.")
            return draft.unlisted_player(name, [position] if position else [])
        wanted = request["player"]
        found = [p for p in draft.board.players if (p.name, p.team) == (wanted["name"], wanted["team"])]
        if not found:
            raise ValueError(f"{wanted['name']} is no longer on your list.")
        return next((p for p in found if not p.drafted), found[0])

    def _undo(self, draft: Draft, request: dict) -> str:
        undone = draft.undo()
        if not undone:
            raise ValueError("There is nothing to undo.")
        if undone[0].player:
            return f"Took back pick {undone[0].pick_number}, {undone[0].player.name}."
        if len(undone) == 1:
            return f"Took back pick {undone[0].pick_number}, which was marked missed."
        return f"Took back picks {undone[0].pick_number} to {undone[-1].pick_number}, which were marked missed."

    def _move(self, draft: Draft, request: dict) -> str:
        number = int(request["pick"])
        draft.move_to(number)
        return f"Pick {number} is next."

    def _start(self, draft: Draft, request: dict) -> str:
        draft.start(int(request["position"]))
        return f"New draft started. You pick number {draft.position} in round 1."


def _who(draft: Draft, pick: DraftPick) -> str:
    return "you" if pick.drafter == "me" else f"Team {draft.config.team_picking(pick.pick_number)}"
