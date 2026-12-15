# autotrader

Indodax crypto spot bot (long only, no leverage). Backtest and paper trading only; no live orders yet.
Includes an AI bot: multi-coin screening, TP/SL, risk limits, and an LLM news filter that can only block trades.

```bash
uv sync                                   # install
uv run autotrader fetch                   # download BTC/IDR 4h candles to data/
uv run autotrader backtest                # SMA 20/50 backtest, writes results/
uv run qtmath-check results/BTCIDR_240_sma20_50_daily_returns.csv --column ret --periods 365 --trials 1
uv run autotrader screen --trials 1       # same strategy on the most liquid IDR coins
uv run autotrader screen --strategy tpsl  # backtest the AI bot's TP/SL rules on many coins
uv run autotrader bot --tf 240            # AI bot, fake Rp1,000,000, logs in bot_240/ (needs .env, or --no-news)
uv run autotrader paper                   # live prices, fake Rp10,000,000, state in paper/
uv run pytest -q                          # tests
```

Every command takes `--help`. Learning path: [LEARN.md](LEARN.md).

| File | Job |
|---|---|
| `src/autotrader/indodax.py` | Indodax public data: candles, bid/ask, fee |
| `src/autotrader/strategy.py` | prices to target position (1 = coin, 0 = IDR) |
| `src/autotrader/backtest.py` | simulate the strategy on history, with fees |
| `src/autotrader/screen.py` | filter liquid coins, backtest each, deflate verdicts for all trials |
| `src/autotrader/rules.py` | AI bot rules: entry, net take-profit, ATR stop-loss, TP/SL backtest |
| `src/autotrader/news.py` | RSS headlines + LLM veto (Command Code / any OpenAI-compatible API) |
| `src/autotrader/bot.py` | AI bot loop: screen, Kelly-capped sizing, TP/SL watch, daily loss limit, kill switch |
| `src/autotrader/paper.py` | run the strategy live with a fake wallet |
| `src/autotrader/__init__.py` | command line |

Not financial advice. Crypto can lose most of its value fast.
