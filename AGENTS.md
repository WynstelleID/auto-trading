# AGENTS.md

Indodax crypto spot bot, Python 3.13, managed with uv.

- Install: `uv sync`
- Tests: `uv run pytest -q`
- CLI: `uv run autotrader {fetch,backtest,screen,bot,paper} --help`
- Strategy check: `uv run qtmath-check <returns.csv> --column ret --periods 365 --trials N`

Notes:
- Candles come from `https://indodax.com/tradingview/history_v2` (undocumented, max ~649 bars per call, so `indodax.candles` pages in 600-bar windows).
- `screen` uses `/api/summaries`; verdicts call `qtmath.check.check_strategy` with n_trials = coins x `--trials`.
- AI bot: `rules.py` (shared by backtest `screen --strategy tpsl` and live `bot.py`), `news.py` (LLM may only veto; errors veto). LLM config in `.env`: `LLM_API_KEY`, `LLM_BASE_URL` (default Command Code Provider API, OpenAI-compatible), `LLM_MODEL`.
- Risk limits are hard-coded in `bot.Risk` (user chose conservative: 0.5%/trade, 2 positions, -2% daily stop).
- Indodax API has no stop orders (`stop_limit_not_available`); stops are watched by the bot loop.
- Indodax taker fee 0.2% (`/api/pairs`), crypto trades 365 days/year.
- `quant-trading-math` is pinned to a git commit in `pyproject.toml`.
- No live trading code exists yet; it must use trade-only API keys from `.env`, never committed.
- `data/`, `results/`, `paper*/`, `bot_*/`, `.env` are generated/secret and git-ignored.
- User is learning; `LEARN.md` is the step-by-step guide. Keep it in sync with CLI changes.
