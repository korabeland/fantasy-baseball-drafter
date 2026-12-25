"""One league's saved draft, shared by the board page and the typed commands."""

from __future__ import annotations

import json
import os
import time
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path

from config_loader import DerivedConfig, LeagueConfig

from .draft_board import DraftBoard
from .player import DraftPick, Player, UnlistedPlayer
from .roster import Roster

REPO_ROOT = Path(__file__).resolve().parent.parent

NO_NAME = "Player not on my list"


@dataclass(frozen=True)
class LeagueFiles:
    """Where one league keeps its settings, players and saved draft."""

    config: Path
    derived: Path
    players: Path
    state: Path
    invented: bool = False

    @classmethod
    def in_folder(cls, folder: str | Path = ".") -> "LeagueFiles":
        folder = Path(folder)
        return cls(
            config=folder / "config" / "league_config.json",
            derived=folder / "config" / "derived_config.json",
            players=folder / "data" / "ranked_players.json",
            state=folder / "data" / "draft_state.json",
        )

    @classmethod
    def sample(cls) -> "LeagueFiles":
        folder = REPO_ROOT / "sample"
        return cls(
            config=folder / "league_config.json",
            derived=folder / "derived_config.json",
            players=folder / "ranked_players.json",
            state=REPO_ROOT / "data" / "sample_draft_state.json",
            invented=True,
        )


class SavedDraftError(ValueError):
    """The saved draft cannot be used, and only starting over will help."""


class Draft:
    """A snake draft in exact pick order.

    The entry at index n of the log is always overall pick n + 1. A pick that went by
    unrecorded still takes its entry, with no player, so the turn never drifts.
    """

    def __init__(self, files: LeagueFiles, resume: bool = True):
        self.files = files
        self.config = LeagueConfig(files.config)
        self.derived = DerivedConfig(files.derived)
        self.board = DraftBoard.from_json(files.players)
        self.rounds = self._empty_roster().total_slots
        self.position = self.config.draft_position
        if not self._is_position(self.position):
            self.position = None
        self._shared_names = {
            name for name, count in Counter(p.name for p in self.board.players).items() if count > 1
        }
        # Edits to earlier picks, newest last: {"pick", "after", "was"}. "after" is how
        # many picks were recorded at the time, which tells undo what happened last.
        self._changes: list[dict] = []
        if resume and files.state.exists():
            self._load()
        self.config.draft_position = self.position

    # Where the draft stands

    @property
    def log(self) -> list[DraftPick]:
        return self.board.draft_log

    @property
    def team_count(self) -> int:
        return self.config.team_count

    @property
    def total_picks(self) -> int:
        return self.rounds * self.team_count

    @property
    def next_number(self) -> int:
        return len(self.log) + 1

    @property
    def current_round(self) -> int:
        return min(self.config.round_of(self.next_number), self.rounds)

    @property
    def is_over(self) -> bool:
        return self.next_number > self.total_picks

    def is_mine(self, number: int) -> bool:
        return self.config.team_picking(number) == self.position

    def next_turn(self, team: int, start: int | None = None) -> int | None:
        """The first pick from start on, or from now, that belongs to a team."""
        start = start or self.next_number
        for number in range(start, min(start + 2 * self.team_count, self.total_picks + 1)):
            if self.config.team_picking(number) == team:
                return number
        return None

    @property
    def my_next_number(self) -> int | None:
        return self.next_turn(self.position) if self.position else None

    @property
    def missed(self) -> list[DraftPick]:
        return [pick for pick in self.log if pick.player is None]

    @property
    def roster(self) -> Roster:
        return self._fill_roster(pick for pick in self.log if pick.drafter == "me")

    def roster_of(self, team: int) -> Roster:
        return self._fill_roster(
            pick for pick in self.log if self.config.team_picking(pick.pick_number) == team
        )

    # Recording

    def start(self, position: int) -> None:
        """Begin again with no picks."""
        if not self._is_position(position):
            raise ValueError(f"Draft position must be from 1 to {self.team_count}.")
        while self.log:
            self._pop()
        self._changes = []
        self.position = position
        self.config.draft_position = position

    def record(self, number: int, player: Player) -> DraftPick:
        """Put a player at a pick number: the next one, a later one, or a change to an earlier one."""
        if player.drafted:
            raise ValueError(f"{player.name} has already been drafted (by {player.drafted_by})")
        if not 1 <= number <= self.total_picks:
            raise ValueError(f"There is no pick {number}. This draft has {self.total_picks} picks.")
        if number < self.next_number:
            pick = self.log[number - 1]
            self._changes.append({"pick": number, "after": len(self.log), "was": self._entry(pick)})
            self._assign(pick, player)
            return pick
        self._skip_to(number)
        return self._append(player)

    def record_for(self, player: Player, mine: bool) -> DraftPick:
        """Record a pick knowing whether it was mine but not which pick it was."""
        if mine and self.position is None:
            raise ValueError("Draft position not set. Run: draft_helper.py init <position>")
        number = self._slot_for(mine)
        if number > self.total_picks:
            raise ValueError("Your last pick is already made." if mine else "Every pick of this draft is recorded.")
        return self.record(number, player)

    def unlisted_player(self, name: str = "", positions: list[str] | None = None) -> Player:
        """A player for someone not on the ranked list, unless the list does have that exact name."""
        name = " ".join(name.split())
        for player in [*self.board.players, *(pick.player for pick in self.log if pick.player)]:
            if name and player.name.lower() == name.lower():
                return player
        return UnlistedPlayer(name=name or NO_NAME, team="", positions=positions or [], overall_rank=0)

    def move_to(self, number: int) -> None:
        """Correct which pick is next. Moving on leaves missed picks, moving back takes picks back."""
        if not 1 <= number <= self.total_picks:
            raise ValueError(f"The next pick must be from 1 to {self.total_picks}.")
        self._skip_to(number)
        while self.next_number > number:
            self._pop()
        self._changes = [
            {**change, "after": min(change["after"], len(self.log))}
            for change in self._changes if change["pick"] <= len(self.log)
        ]

    def set_round(self, round_number: int) -> None:
        """Move to a round without losing any recorded pick."""
        if not 1 <= round_number <= self.rounds:
            raise ValueError(f"This draft has {self.rounds} rounds.")
        if round_number == self.current_round:
            return
        first = (round_number - 1) * self.team_count + 1
        recorded = max((pick.pick_number for pick in self.log if pick.player), default=0)
        if first < self.next_number and self.config.round_of(recorded + 1) > round_number:
            raise ValueError(
                f"Pick {recorded} is recorded, so the draft is past round {round_number}. "
                "Undo picks to go back."
            )
        self.move_to(max(first, recorded + 1) if first < self.next_number else first)

    def undo(self) -> list[DraftPick]:
        """Take back the last thing recorded: one pick, one changed pick, or one run of missed picks."""
        if not self.log:
            return []
        if self._changed_last():
            change = self._changes.pop()
            pick = self.log[change["pick"] - 1]
            undone = replace(pick)
            self._assign(pick, self._saved_player(change["was"]))
            return [undone]
        undone = [self._pop()]
        while undone[0].player is None and self.log and self.log[-1].player is None and not self._changed_last():
            undone.insert(0, self._pop())
        return undone

    def save(self) -> None:
        state = {
            "draft_position": self.position,
            "current_round": self.current_round,
            "picks": [self._entry(pick) for pick in self.log],
        }
        if self._changes:
            state["changes"] = self._changes
        self.files.state.parent.mkdir(parents=True, exist_ok=True)
        unfinished = self.files.state.with_name(f"{self.files.state.name}.{os.getpid()}.tmp")
        unfinished.write_text(json.dumps(state, indent=2), encoding="utf-8")
        for attempts_left in range(20, -1, -1):
            try:
                os.replace(unfinished, self.files.state)
                return
            except PermissionError:
                # Windows refuses to replace a file while another program, such as the
                # board or a virus scanner, has it open. Those reads last milliseconds.
                if not attempts_left:
                    unfinished.unlink()
                    raise
                time.sleep(0.05)

    # Internals

    def _is_position(self, position) -> bool:
        return isinstance(position, int) and 1 <= position <= self.team_count

    def _empty_roster(self) -> Roster:
        return Roster(self.config.roster_slots, self.derived.flex_eligibility_sets)

    def _fill_roster(self, picks) -> Roster:
        roster = self._empty_roster()
        for pick in picks:
            slot = roster.best_slot_for(pick.player) if pick.player else None
            if slot:
                roster.add_player(pick.player, slot)
        return roster

    def _slot_for(self, mine: bool) -> int:
        """Which pick a typed command means."""
        number = self.next_number
        if self.position is None or self.is_mine(number) == mine:
            return number
        if mine:
            # Rivals' picks are often typed before mine, which leaves mine marked missed.
            for pick in self.log[-self.team_count:]:
                if pick.player is None and pick.drafter == "me":
                    return pick.pick_number
        while self.is_mine(number) != mine:
            number += 1
        return number

    def _skip_to(self, number: int) -> None:
        while self.next_number < number:
            self._append(None)

    def _append(self, player: Player | None, drafter: str = "opponent") -> DraftPick:
        number = self.next_number
        if self.position is not None:
            drafter = "me" if self.is_mine(number) else "opponent"
        pick = DraftPick(number, self.config.round_of(number), None, drafter)
        self.log.append(pick)
        self._assign(pick, player)
        return pick

    def _pop(self) -> DraftPick:
        undone = replace(self.log[-1])
        self._assign(self.log[-1], None)
        self.log.pop()
        return undone

    def _assign(self, pick: DraftPick, player: Player | None) -> None:
        if pick.player:
            pick.player.drafted = False
            pick.player.drafted_by = pick.player.draft_round = pick.player.draft_pick = None
        pick.player = player
        if player:
            player.drafted = True
            player.drafted_by = pick.drafter
            player.draft_round = pick.round_number
            player.draft_pick = pick.pick_number

    def _changed_last(self) -> bool:
        return bool(self._changes) and self._changes[-1]["after"] == len(self.log)

    def _entry(self, pick: DraftPick) -> dict:
        player = pick.player
        entry = {"name": player.name if player else None, "drafter": pick.drafter, "round": pick.round_number}
        if isinstance(player, UnlistedPlayer):
            entry["listed"] = False
            if player.positions:
                entry["positions"] = player.positions
        elif player and player.name in self._shared_names:
            entry["team"] = player.team
        return entry

    def _saved_player(self, entry: dict) -> Player | None:
        if entry["name"] is None:
            return None
        same_name = [p for p in self.board.players if p.name == entry["name"] and not p.drafted]
        same_team = [p for p in same_name if p.team == entry.get("team")]
        for player in same_team or same_name:
            return player
        # Rankings built again after the draft began can drop a name already picked.
        return UnlistedPlayer(
            name=entry["name"], team="", positions=list(entry.get("positions", [])), overall_rank=0
        )

    def _load(self) -> None:
        try:
            state = json.loads(self.files.state.read_text(encoding="utf-8"))
            position = state.get("draft_position") or self.position
            if position is not None and not self._is_position(position):
                raise SavedDraftError(
                    f"The saved draft is for position {position}, but this league has {self.team_count} teams."
                )
            self.position = position
            for entry in state["picks"]:
                self._replay(entry)
            self._changes = list(state.get("changes", []))
        except SavedDraftError:
            raise
        except (AttributeError, KeyError, TypeError, ValueError) as error:
            raise SavedDraftError(f"The saved draft in {self.files.state} cannot be read.") from error

    def _replay(self, entry: dict) -> None:
        # Drafts saved before picks were numbered can lack some of a round's picks. The
        # round and who picked then say how many went by.
        self._skip_to((min(entry["round"], self.rounds) - 1) * self.team_count + 1)
        player = self._saved_player(entry)
        if player is None or self.position is None:
            self._append(player, entry["drafter"])
            return
        number = self._slot_for(entry["drafter"] == "me")
        if number < self.next_number:
            self._assign(self.log[number - 1], player)
        else:
            self._skip_to(number)
            self._append(player)
