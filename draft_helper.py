"""Non-interactive draft helper for Claude Code mobile workflow.

Each invocation loads state from disk, executes a command, saves state, prints output.
Called via: python draft_helper.py <command> [args]
"""

from __future__ import annotations

import argparse
import sys

from agents.orchestrator import Orchestrator
from models.draft import Draft, LeagueFiles, SavedDraftError
from models.draft_board import PlayerNotFoundError
from models.player import DraftPick, Player, UnlistedPlayer


def _positions(pick: DraftPick) -> str:
    if isinstance(pick.player, UnlistedPlayer) and not pick.player.positions:
        return "not on list"
    return "/".join(pick.player.positions)


class DraftHelper:
    """Stateless draft helper -- loads from disk, acts, saves."""

    def __init__(self, resume: bool = True):
        self.files = LeagueFiles.in_folder()
        self.draft = Draft(self.files, resume=resume)

    def _find(self, name: str, unlisted: bool) -> Player:
        if unlisted:
            return self.draft.unlisted_player(name)
        try:
            return self.draft.board.find_player(name)
        except PlayerNotFoundError as e:
            raise ValueError(f"{e}. If the name is right, count the pick by adding --unlisted") from e

    def cmd_init(self, position: int):
        self.draft.start(position)
        self.draft.save()
        print(f"Draft initialized. Position: {position}/{self.draft.team_count}")
        print(f"Players loaded: {len(self.draft.board.players)}")

    def cmd_pick(self, names: list[str], unlisted: bool = False):
        recorded = 0
        results = []
        for i, name in enumerate(names):
            try:
                player = self._find(name, unlisted)
            except ValueError as e:
                results.append(f"  Error: {e}")
                # Skipping a pick would hand every later name to the wrong team.
                if names[i + 1:]:
                    results.append(f"  Not recorded, to keep the picks in order: {', '.join(names[i + 1:])}")
                break
            try:
                pick = self.draft.record_for(player, mine=False)
            except ValueError as e:
                results.append(f"  Error: {e}")
                continue
            recorded += 1
            results.append(f"  Drafted: {player.name} ({_positions(pick)}) [opponent]")

        self.draft.save()
        print(f"Recorded {recorded} pick(s):")
        print("\n".join(results))

    def cmd_me(self, name: str, unlisted: bool = False):
        expected = self.draft.next_number
        pick = self.draft.record_for(self._find(name, unlisted), mine=True)
        filled = self.draft.roster.slots.items()
        slot = next((pos for pos, slot in filled if any(p is pick.player for p in slot.filled)), None)
        print(f"My pick: {pick.player.name} ({_positions(pick)}) {f'-> {slot}' if slot else '[no open slot!]'}")
        if pick.pick_number > expected:
            print(f"  Recorded as pick {pick.pick_number}, so {expected} to {pick.pick_number - 1} are marked missed.")
        elif pick.pick_number < expected:
            print(f"  Recorded as pick {pick.pick_number}, which was marked missed.")

        self.draft.save()
        self._print_needs_and_targets()

    def _print_needs_and_targets(self):
        roster = self.draft.roster
        needs = roster.needs()
        urgency = roster.urgency()
        critical = [p for p in needs if urgency.get(p) == "critical"]
        moderate = [p for p in needs if urgency.get(p) == "moderate"]

        print(f"\n--- NEEDS ---")
        if critical:
            print(f"  Critical: {', '.join(critical)}")
        if moderate:
            print(f"  Moderate: {', '.join(moderate)}")
        other = [p for p in needs if p not in critical and p not in moderate]
        if other:
            print(f"  Open: {', '.join(other)}")

        next_pick_number = self.draft.my_next_number
        if next_pick_number is None:
            print("\n--- TARGETS ---")
            print("  None. Your last pick is made.")
            return

        available = self.draft.board.available()
        picks_before_us = next_pick_number - len(self.draft.log)
        adp_cutoff = next_pick_number - int(picks_before_us * 0.7)

        picks_left = self.draft.board.my_picks_left(roster.total_slots, self.draft.current_round)

        scored = []
        for p in available:
            if p.overall_rank < adp_cutoff or not roster.has_room_for(p, picks_left):
                continue

            if any(pos in critical for pos in p.positions):
                need_level = "critical"
            elif roster.starting_spots_for(p):
                need_level = "moderate"
            else:
                need_level = "none"

            scored.append({"player": p, "need_level": need_level})

        def sort_key(s):
            need_priority = {"critical": 0, "moderate": 1, "none": 2}
            return (need_priority.get(s["need_level"], 2), s["player"].overall_rank)

        scored.sort(key=sort_key)
        targets = scored[:5]
        print(f"\n--- TARGETS (Round {self.draft.config.round_of(next_pick_number)}, Pick ~{next_pick_number}) ---")
        for i, t in enumerate(targets, 1):
            p = t["player"]
            positions = "/".join(p.positions)
            tag = ""
            if t["need_level"] == "critical":
                tag = " [FILLS CRITICAL NEED]"
            elif t["need_level"] == "moderate":
                tag = " [fills need]"
            print(f"  {i}. {p.name} ({positions}) - Rank {p.overall_rank}, Tier {p.tier}{tag}")

    def cmd_rec(self):
        if self.draft.position is None:
            print("Error: Draft position not set. Run: draft_helper.py init <position>")
            return

        orchestrator = Orchestrator(self.draft.config, self.draft.derived)
        recommendations = orchestrator.recommend(self.draft.roster, self.draft.board, self.draft.current_round)

        if not recommendations:
            print("No recommendations available.")
            return

        best = recommendations[0]
        positions = "/".join(best.player.positions)
        print(f">>> PICK: {best.player.name} ({positions}) -- Rank {best.player.overall_rank}, Tier {best.player.tier}")
        print(f"    Why: {best.rationale}")

    def cmd_board(self, position: str | None = None):
        best = self.draft.board.best_available(15, position=position)
        header = "Best available" + (f" at {position}" if position else "")
        print(header)
        for i, p in enumerate(best, 1):
            positions = "/".join(p.positions)
            print(f"  {i:2}. {p.name} ({positions}) - Rank {p.overall_rank}, Tier {p.tier}")

    def cmd_roster(self):
        print(self.draft.roster.summary())

    def cmd_status(self):
        available = len(self.draft.board.available())
        drafted = len(self.draft.log)
        my_picks = sum(1 for p in self.draft.log if p.drafter == "me")
        roster = self.draft.roster
        needs = roster.needs()

        print(f"Round: {self.draft.current_round} | Position: {self.draft.position or 'not set'}")
        print(f"Picks: {drafted} total, {my_picks} mine | Available: {available}")
        print(f"Roster: {roster.total_filled}/{roster.total_slots} filled | Open needs: {len(needs)}")
        if self.draft.is_over:
            print("Next: none, every pick is recorded")
        elif self.draft.position:
            whose = "mine" if self.draft.is_mine(self.draft.next_number) else (
                f"team {self.draft.config.team_picking(self.draft.next_number)}"
            )
            print(f"Next: pick {self.draft.next_number}, {whose}")
        if self.draft.missed:
            print(f"Missed picks: {', '.join(str(pick.pick_number) for pick in self.draft.missed)}")

        urgency = roster.urgency()
        critical = [p for p, l in urgency.items() if l == "critical"]
        if critical:
            print(f"Critical needs: {', '.join(critical)}")

    def cmd_resume(self):
        if not self.files.state.exists():
            print("No draft in progress. Run: draft_helper.py init <position>")
            return

        print("=" * 50)
        print("DRAFT RESUME")
        print("=" * 50)
        self.cmd_status()

        print(f"\n{'=' * 50}")
        print("MY ROSTER")
        print("=" * 50)
        self.cmd_roster()

        recent = self.draft.log[-12:]
        if recent:
            print(f"\n{'=' * 50}")
            print(f"LAST {len(recent)} PICKS")
            print("=" * 50)
            for pick in recent:
                tag = "ME" if pick.drafter == "me" else "opp"
                who = f"{pick.player.name} ({_positions(pick)})" if pick.player else "(missed)"
                print(f"  [{tag}] {who} - Rd {pick.round_number}")

        print(f"\n{'=' * 50}")
        print("RECOMMENDATION")
        print("=" * 50)
        self.cmd_rec()

    def cmd_round(self, n: int):
        self.draft.set_round(n)
        self.draft.save()
        print(f"Round set to {n}")

    def cmd_undo(self, count: int = 1):
        undone = []
        while len(undone) < count and self.draft.log:
            undone += [pick.player.name for pick in self.draft.undo() if pick.player]

        self.draft.save()
        if undone:
            print(f"Undone {len(undone)} pick(s): {', '.join(undone)}")
        else:
            print("Nothing to undo.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Fantasy Baseball Draft Helper (non-interactive)"
    )
    subparsers = parser.add_subparsers(dest="command", help="Command to run")

    init_p = subparsers.add_parser("init", help="Initialize draft with position")
    init_p.add_argument("position", type=int, help="Draft position")

    pick_p = subparsers.add_parser("pick", help="Record opponent picks")
    pick_p.add_argument("names", nargs="+", help="Player name(s), in the order they were picked")
    pick_p.add_argument("--unlisted", action="store_true", help="Count names that are not on your list")

    me_p = subparsers.add_parser("me", help="Record my pick")
    me_p.add_argument("name", help="Player name")
    me_p.add_argument("--unlisted", action="store_true", help="Count a name that is not on your list")

    subparsers.add_parser("rec", help="Get pick recommendations")

    board_p = subparsers.add_parser("board", help="Show best available")
    board_p.add_argument("position", nargs="?", default=None, help="Filter by position")

    subparsers.add_parser("roster", help="Show my roster")
    subparsers.add_parser("status", help="Quick summary")
    subparsers.add_parser("resume", help="Full context dump for new session")

    round_p = subparsers.add_parser("round", help="Set current round")
    round_p.add_argument("n", type=int, help="Round number")

    undo_p = subparsers.add_parser("undo", help="Undo last N picks")
    undo_p.add_argument("count", nargs="?", type=int, default=1, help="Number of picks to undo")

    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(1)

    try:
        # Starting over must work even when the saved draft cannot be read.
        helper = DraftHelper(resume=args.command != "init")
    except FileNotFoundError as e:
        print(f"Error loading data: {e}")
        sys.exit(1)
    except SavedDraftError as e:
        print(f"Error: {e} Start over with: draft_helper.py init <position>")
        sys.exit(1)

    try:
        if args.command == "init":
            helper.cmd_init(args.position)
        elif args.command == "pick":
            helper.cmd_pick(args.names, args.unlisted)
        elif args.command == "me":
            helper.cmd_me(args.name, args.unlisted)
        elif args.command == "rec":
            helper.cmd_rec()
        elif args.command == "board":
            pos = args.position.upper() if args.position else None
            helper.cmd_board(pos)
        elif args.command == "roster":
            helper.cmd_roster()
        elif args.command == "status":
            helper.cmd_status()
        elif args.command == "resume":
            helper.cmd_resume()
        elif args.command == "round":
            helper.cmd_round(args.n)
        elif args.command == "undo":
            helper.cmd_undo(args.count)
    except ValueError as e:
        print(f"Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
