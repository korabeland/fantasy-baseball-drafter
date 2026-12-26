# Draft-screenshot workflow

Use this when the user sends a screenshot of the draft board during a live draft.

1. Read the screenshot and extract the player names.
2. Run `pick` with the names in the order they were picked. The round moves by itself. Run `round` only to correct it.
3. Run `rec` to get the recommendation.
4. Report the pick and the recommendation to the user.

The `pick`, `round` and `rec` commands are listed in `AGENTS.md`.
