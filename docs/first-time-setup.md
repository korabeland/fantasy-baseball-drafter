# First-time setup

Use this when `config/derived_config.json` does not exist yet. The steps run in order.

1. Run `python setup.py` to enter the league configuration.
2. Import player data from a CSV file, screenshots or a web fetch. See the import commands in `AGENTS.md`.
3. Run `python research/build_rankings.py` to generate the rankings.
4. Optionally create `research/strategic_adjustments.json` through research prompts.

Before step 4, check which research tools are available:

- **Perplexity MCP available:** research positional scarcity, sleepers and busts, and player news.
- **No research tools:** ask targeted questions and build the adjustments from the answers.
- **Always possible:** generate rank adjustments from projection math, which needs no external tool.
