"""Everything the board page shows, as plain data.

Nothing here starts a server, a thread or a socket, so another host can use it as it is.
"""

from __future__ import annotations

from agents.orchestrator import Orchestrator
from agents.roster_tracker import RosterTrackerAgent
from models.draft import NO_NAME, Draft
from models.player import Player
from models.roster import Roster

from . import words
from .reasons import Reasons

FLEXIBLE_SPOTS = {"IF", "MI", "CI", "UTIL", "P", "BN", "IL"}
OUTFIELD = ("LF", "CF", "RF")
NAME_ENDINGS = {"jr", "sr", "ii", "iii", "iv"}


def board_facts(draft: Draft) -> dict:
    facts = {
        "invented": draft.files.invented,
        "league": draft.config.league_name,
        "listSize": len(draft.board.players),
        "teamCount": draft.team_count,
        "rounds": draft.rounds,
        "position": draft.position,
        "recorded": len(draft.log),
    }
    if draft.position is None:
        return {**facts, "phase": "start"}

    categories = _categories(draft)
    rosters = {team: draft.roster_of(team) for team in range(1, draft.team_count + 1)}
    return {
        **facts,
        "phase": "over" if draft.is_over else "drafting",
        "turn": _turn(draft),
        "order": [draft.config.team_picking(n) for n in range(1, draft.total_picks + 1)],
        "log": [
            {"number": pick.pick_number, "name": pick.player.name if pick.player else None,
             "short": last_name(pick.player) if pick.player else None}
            for pick in draft.log
        ],
        "advice": _advice(draft, categories),
        "players": [_player(draft, player) for player in draft.board.available()],
        "positions": [{"code": code, "name": words.capital(words.position(code))} for code in _positions(draft)],
        "teams": [_team(draft, team, roster) for team, roster in rosters.items()],
        "categories": [
            {"name": words.capital(words.category(code)), "group": category["group"],
             "total": category["total_text"], "target": category["target_text"],
             "percent": min(100, category["percent"]), "lowerIsBetter": category["lower_is_better"]}
            for code, category in categories.items()
        ],
        "behind": _behind(categories),
        "scarce": _scarce(draft, rosters),
    }


def _turn(draft: Draft) -> dict | None:
    if draft.is_over:
        return None
    number = draft.next_number
    mine = draft.is_mine(number)
    following = draft.next_turn(draft.position, number + 1 if mine else number)
    return {
        "number": number,
        "round": draft.current_round,
        "team": draft.config.team_picking(number),
        "mine": mine,
        "myNext": following,
        "othersFirst": following - number - (1 if mine else 0) if following else None,
    }


def _advice(draft: Draft, categories: dict) -> dict:
    if draft.is_over:
        return {"picks": [], "note": "Every pick is recorded. The draft is finished."}
    roster = draft.roster
    if draft.my_next_number is None:
        return {"picks": [], "note": "Your last pick is made. Keep recording the other teams to finish the draft."}
    available = draft.board.available()
    if not available:
        return {
            "picks": [],
            "note": f"Your player list has run out: all {len(draft.board.players)} are drafted. "
                    "Record each pick that is left with Not on my list.",
        }
    suggestions = Orchestrator(draft.config, draft.derived).recommend(roster, draft.board, draft.current_round)
    if not suggestions:
        open_spots = ", ".join(
            f"{roster.slots[code].remaining} {words.spot(code)}" for code in roster.needs()
        )
        return {
            "picks": [],
            "note": f"Nobody left on your list fits your open spots ({open_spots}). "
                    "Record your pick with Not on my list.",
        }
    reasons = Reasons(draft, categories)
    return {
        "picks": [
            {**_player(draft, suggestion.player), "reasons": reasons.for_player(suggestion.player)}
            for suggestion in suggestions
        ],
        "note": "",
    }


def _player(draft: Draft, player: Player) -> dict:
    derived = draft.derived
    codes = derived.hitting_cats if player.is_hitter else derived.pitching_cats
    return {
        "name": player.name,
        "short": last_name(player),
        "team": player.team,
        "positions": player.positions,
        "codes": "/".join(_exact_positions(player)),
        "plays": words.capital(" and ".join(_named_positions(player))),
        "rank": player.overall_rank,
        "stats": [
            {"name": words.short_category(code),
             "value": words.stat(code, player.projected_stats[code], code in derived.ratio_stats)}
            for code in derived.season_targets
            if code in codes and player.projected_stats.get(code) is not None
        ],
    }


def _exact_positions(player: Player) -> list[str]:
    """Left field says more than outfield, so the wider name goes when both are listed."""
    return [code for code in player.positions if code != "OF" or not set(OUTFIELD) & set(player.positions)]


def _named_positions(player: Player) -> list[str]:
    return [words.spot(code) for code in _exact_positions(player)]


def last_name(player: Player) -> str:
    if player.name == NO_NAME:
        return "Not listed"
    parts = player.name.split()
    if len(parts) > 2 and parts[-1].strip(".").lower() in NAME_ENDINGS:
        return " ".join(parts[-2:])
    return parts[-1]


def _positions(draft: Draft) -> list[str]:
    """Positions a player holds, leaving out spots that take several positions."""
    split_outfield = any(code in draft.config.roster_slots for code in OUTFIELD)
    return [
        code for code in draft.derived.tracked_positions
        if code not in FLEXIBLE_SPOTS and not (code == "OF" and split_outfield)
    ]


def _team(draft: Draft, team: int, roster: Roster) -> dict:
    placed = roster.all_players
    picks = [pick for pick in draft.log if draft.config.team_picking(pick.pick_number) == team]
    return {
        "team": team,
        "mine": team == draft.position,
        "next": draft.next_turn(team),
        "filled": len(picks),
        "spots": [
            {"code": code, "name": words.capital(words.spot(code)), "open": slot.remaining,
             "players": [player.name for player in slot.filled]}
            for code, slot in roster.slots.items() if code != "IL"
        ],
        "extra": [
            pick.player.name for pick in picks
            if pick.player and not any(player is pick.player for player in placed)
        ],
        "missed": sum(1 for pick in picks if pick.player is None),
    }


def _categories(draft: Draft) -> dict:
    derived = draft.derived
    analysis = RosterTrackerAgent(derived).analyze(draft.roster)
    categories = {}
    for code, target in derived.season_targets.items():
        ratio = code in derived.ratio_stats

        def show(value: float, code: str = code, ratio: bool = ratio) -> str:
            return words.stat(code, value, ratio)

        total = analysis["category_totals"].get(code, 0)
        percent = analysis["category_coverage"].get(code, 0)
        if percent < 100:
            # Rounding must not call a category done while it is short.
            percent = min(99, round(percent))
        categories[code] = {
            "group": "Hitting" if code in derived.hitting_cats else "Pitching",
            "ratio": ratio,
            "lower_is_better": code in derived.inverted_stats,
            "total": total,
            "target": target,
            "percent": int(percent),
            "show": show,
            "total_text": show(total) if total or not ratio else "none yet",
            "target_text": show(target),
        }
    return categories


def _behind(categories: dict) -> str:
    started = {code: c for code, c in categories.items() if c["total"] and c["percent"] < 100}
    if not started:
        return ""
    code = min(started, key=lambda code: started[code]["percent"])
    return f"Furthest behind: {words.category(code)}, at {started[code]['percent']}% of target."


def _scarce(draft: Draft, rosters: dict[int, Roster]) -> list[dict]:
    rows = []
    for code in _positions(draft):
        if code not in draft.config.roster_slots:
            continue
        there = draft.board.available(code)
        best = [player for player in there if player.tier == there[0].tier]
        rows.append({
            "name": words.capital(words.position(code, 2)),
            "best": len(best),
            "left": len(there),
            "rivals": sum(
                1 for team, roster in rosters.items()
                if team != draft.position and not roster.slots[code].is_full
            ),
            "mine": not rosters[draft.position].slots[code].is_full,
        })
    rows.sort(key=lambda row: (not (row["mine"] or row["rivals"]), row["best"], row["left"]))
    return rows
