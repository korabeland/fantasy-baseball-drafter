"""Plain reasons for a suggested pick.

Every sentence is written from the figures it states, never from the suggestion's score,
so a reason can always be checked against the page.
"""

from __future__ import annotations

from models.draft import Draft
from models.player import Player

from . import words


class Reasons:
    def __init__(self, draft: Draft, categories: dict):
        self.draft = draft
        self.roster = draft.roster
        self.available = draft.board.available()
        self.categories = categories
        self._rivals = self._teams_before_my_next_turn()

    def for_player(self, player: Player) -> list[str]:
        """Up to three sentences, the most useful first."""
        slot = self.roster.best_slot_for(player)
        position = slot if slot in player.positions else player.primary_position
        found = [
            self._fit(player, slot),
            self._last_at_level(player, position),
            self._category(player),
            self._fallen(player),
            self._rivals_need(position),
            self._standing(player),
            self._next_best(player, position),
        ]
        return [reason for reason in found if reason][:3]

    def _fit(self, player: Player, slot: str | None) -> str | None:
        if slot is None:
            return None
        remaining = self.roster.slots[slot].remaining
        name = words.spot(slot)
        if slot == "BN":
            spots = "1 bench spot" if remaining == 1 else f"{remaining} bench spots"
            return f"A bench pick. You have {spots} open."
        if slot in player.positions and self._nobody_plays(slot):
            return f"You have no {words.position(slot)} yet."
        if remaining == 1:
            return f"Fills your open {name} spot."
        return f"Fills one of your {remaining} open {name} spots."

    def _nobody_plays(self, position: str) -> bool:
        mine = [pick.player for pick in self.draft.log if pick.drafter == "me"]
        # A missed pick, or someone without a known position, may well play there.
        return all(player and player.positions and position not in player.positions for player in mine)

    def _last_at_level(self, player: Player, position: str) -> str | None:
        there = [p for p in self.available if position in p.positions]
        if any(p.tier < player.tier for p in there):
            return None
        same = sum(1 for p in there if p.tier == player.tier)
        lower = [p for p in there if p.tier > player.tier]
        if len(there) == 1:
            return f"The last {words.position(position)} on your list."
        if same == 1:
            after = lower[0].overall_rank
            return (
                f"The last {words.position(position)} at this level. "
                f"The next is ranked {after}, {_places(after - player.overall_rank)} lower."
            )
        if same <= 3 and lower:
            return f"Only {same} {words.position(position, same)} are left at this level."
        return None

    def _category(self, player: Player) -> str | None:
        """How the player helps where the team is furthest from its target."""
        helped = []
        for code, category in self.categories.items():
            value = player.projected_stats.get(code)
            enough = self.draft.derived.above_avg_thresholds.get(code)
            if not value or enough is None or category["percent"] >= 100 or not category["target"]:
                continue
            if value > enough if category["lower_is_better"] else value < enough:
                continue
            helped.append((category["ratio"], category["percent"], -value / category["target"], code, value))
        if not helped:
            return None
        _, _, _, code, value = min(helped)
        category = self.categories[code]
        value_text, name = category["show"](value), words.category(code)
        if category["ratio"]:
            if not category["total"]:
                return f"Projected {name} of {value_text}. Your target is {category['target_text']}."
            return f"Projected {name} of {value_text}. You are at {category['total_text']}, short of {category['target_text']}."
        if not category["total"]:
            return f"Projected for {value_text} {name}. Your target is {category['target_text']}."
        return f"Adds {value_text} {name}. You have {category['total_text']} of {category['target_text']}."

    def _fallen(self, player: Player) -> str | None:
        number = self.draft.next_number
        if number - player.overall_rank >= 3:
            return f"Ranked {player.overall_rank}, and still here at pick {number}."
        if self.available and player is self.available[0]:
            return "The highest ranked player left."
        return None

    def _teams_before_my_next_turn(self) -> tuple[list, str]:
        first = self.draft.next_number
        until = self.draft.my_next_number
        when = "before you"
        if until == first:
            first, when = first + 1, "before your next turn"
            until = self.draft.next_turn(self.draft.position, first)
        teams = {self.draft.config.team_picking(n) for n in range(first, until or first)}
        return [self.draft.roster_of(team) for team in teams], when

    def _rivals_need(self, position: str) -> str | None:
        rosters, when = self._rivals
        need = sum(1 for roster in rosters if position in roster.slots and not roster.slots[position].is_full)
        if need < 2:
            return None
        teams = f"All {need} teams" if need == len(rosters) else f"{need} of the {len(rosters)} teams"
        return f"{teams} picking {when} have an open {words.spot(position)} spot."

    def _standing(self, player: Player) -> str | None:
        if self._fallen(player):
            return None
        place = next(i for i, p in enumerate(self.available, 1) if p is player)
        return f"Ranked {player.overall_rank}, number {place} of the {len(self.available)} players left."

    def _next_best(self, player: Player, position: str) -> str | None:
        for other in self.available:
            if position in other.positions and other.overall_rank > player.overall_rank:
                gap = other.overall_rank - player.overall_rank
                return f"The next {words.position(position)} is ranked {other.overall_rank}, {_places(gap)} lower."
        return None


def _places(count: int) -> str:
    return "1 place" if count == 1 else f"{count} places"
