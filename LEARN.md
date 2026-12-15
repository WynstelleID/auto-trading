# Learn auto trading, step by step

Do the steps in order. Each step has something to read, something to run, and a question you should be able to answer before moving on. Math references point to the levels in [quant-trading-math](https://github.com/51bodila/quant-trading-math) (installed here as `qtmath`).

---

## Step 1. Candles: what the bot sees

The bot never sees "the price". It sees **candles**: for each time block (1 hour, 4 hours, 1 day) the open, high, low, close and volume.

Run:

```bash
uv run autotrader fetch                    # 4h candles, last 1500 days
uv run autotrader fetch --tf 1D --days 3000
```

Open `data/BTCIDR_240.csv` in a spreadsheet. Find the biggest single-candle drop.

Read: `src/autotrader/indodax.py`.

You should know: why the bot must ignore the newest candle until it closes (its close price is not final yet).

---

## Step 2. The strategy: a rule, not a feeling

`sma_cross` holds BTC while the 20-candle average price is above the 50-candle average, and holds IDR otherwise. It is a trend-following rule. It is a teaching baseline, not a secret weapon.

Read: `src/autotrader/strategy.py` (3 lines of logic).

You should know: the output is a **target position** (1 or 0), not "buy" or "sell". Trades happen when the target changes.

---

## Step 3. Backtesting

```bash
uv run autotrader backtest
uv run autotrader backtest --fast 10 --slow 30
uv run autotrader backtest --fee 0           # pretend trading is free
uv run autotrader backtest --fee 0.004       # double the fee (fee + spread + slippage)
uv run autotrader fetch --tf 60 --days 365 && uv run autotrader backtest --tf 60
```

Compare `strategy_return` to `buy_hold_return`, and the two max drawdowns. Max drawdown is the worst fall from a peak: the pain you must survive without switching the bot off.

Read: `src/autotrader/backtest.py`. Look at `signal.shift(1)`. That line prevents **look-ahead bias**: the bot can only act on a candle after it has closed. Remove it and the backtest looks amazing and is a lie. Test `test_no_look_ahead` in `tests/test_bot.py` guards it.

You should know:
- Why does the 1h version do worse? (Hint: count the trades and multiply by 0.2%.)
- Indodax taker fee is 0.2% per trade (from `/api/pairs`). A round trip (buy + sell) costs at least 0.4% plus the spread.

Math: Level 8 (Sharpe, drawdown), Level 9 (spread, execution cost).

---

## Step 4. Is it real or is it luck?

```bash
uv run qtmath-check results/BTCIDR_240_sma20_50_daily_returns.csv --column ret --periods 365 --trials 1
uv run qtmath-check results/BTCIDR_240_sma20_50_daily_returns.csv --column ret --periods 365 --trials 20
```

On Dec 2026 data the same backtest gives **"edge looks real"** with 1 trial and **"no evidence of edge"** with 20 trials. `--trials` is how many ideas or parameter sets you tried before picking this one. Try 20 combos and keep the best, and the best one will look good by luck alone.

Rule: keep an honest count of every variant you test (write it in a notebook), and always pass that count to `--trials`.

Math: Level 2 (standard error, t-stat of a Sharpe, multiple testing), Level 10 (deflated Sharpe, backtest biases).

---

## Step 5. Out-of-sample test

Pick parameters using old data only, then test once on data you never looked at.

```bash
uv run autotrader backtest --end 2024-12-31     # tune here (in-sample)
uv run autotrader backtest --start 2025-01-01   # test once here (out-of-sample)
```

On Dec 2026 data: 2022-2024 (bull market) the strategy made +142% but buy-and-hold made +364%. In 2025-2026 (bear market) the strategy made +22% while buy-and-hold lost 47%. Trend following mostly earns its keep by cutting the big drawdowns, not by beating a bull market.

You should know: why tuning on the out-of-sample period destroys the test. Next level: walk-forward (repeat tune-then-test on rolling windows), Level 10.

---

## Step 5b. Other coins: screening

```bash
uv run autotrader screen --trials 1                 # top 15 liquid IDR coins, 4h, SMA 20/50
uv run autotrader screen --min-volume 5e9 --top 5   # stricter: only very liquid coins
uv run autotrader backtest --symbol SOLIDR          # look closer at one coin (data saved by screen)
```

The filter keeps coins that are easy to trade: 24h volume at least Rp1 billion, spread at most 0.5%, not a stablecoin, at least 365 days of history.

Two traps:
- **Every coin is a trial.** On Dec 2026 data, BTC alone with 1 trial was "edge looks real". Inside a screen of 12 coins, the same BTC result becomes "no evidence of edge". Picking the best-looking coin from a table is the same as trying 12 ideas. Pass your strategy-setting count with `--trials` (verdicts use coins x trials).
- **Survivorship bias.** Only coins that are still listed and liquid today show up. Coins that died are invisible, so past results look better than reality.

Also compare `strategy_max_drawdown` across coins: small coins often fall 80-95%. A -90% coin needs +900% just to get back to even.

---

## Step 6. Paper trading

Same strategy, live Indodax prices, fake Rp10,000,000. It acts once per closed candle, buys at the real ask and sells at the real bid, and pays the fee.

```bash
caffeinate -i uv run autotrader paper        # caffeinate keeps the Mac awake
```

Stop with Ctrl+C; restart any time, the wallet is saved in `paper/state.json`. Outputs:
- `paper/trades.csv`: each fake trade with bid, ask and equity.
- `paper/equity.csv`: equity after every candle.

Other coin: `uv run autotrader paper --symbol SOLIDR --out paper_sol` (separate wallet folder per coin).

Run it for at least 2-4 weeks. A laptop that sleeps will miss candles; for serious runs use a small VPS. Then check:
- Did the trades match what the backtest says for the same dates? (`uv run autotrader fetch` then `uv run autotrader backtest --start <paper start date>`.)
- How wide was the spread (ask minus bid) at trade time, compared to the 0.2% fee?
- `uv run qtmath-check paper/equity.csv --prices --column equity --periods 2190` (2190 = 4h candles per year). Expect "not enough data" for weeks. That is the honest answer.

---

## Step 6b. The AI bot (paper)

What it does every 30 seconds:
1. Checks open positions against the live bid. Price at or below the stop: sell at market (taker fee). Price at or above the take-profit: sell at the TP price (maker fee, like a resting limit order). The bot watches the stop itself because the Indodax API has no stop orders.
2. Once per new candle: screens the liquid coins (same filter as `screen`) and looks for an SMA 20/50 cross up.
3. For each setup:
   - Take-profit = net target (default 2%) + 0.2% taker + 0.1% maker. Stop-loss = 1.5 x ATR, between 1% and 5%. Setups whose stop is wider than the TP are skipped.
   - Backtests the same rules on that coin's last 180 days. Fewer than 10 trades, or a Kelly fraction of zero or less (`qtmath.kelly_fraction`): skip.
   - AI reads the last 24h of Cointelegraph and Decrypt headlines and may veto (hack, delisting, regulation, crash). It can only block. Errors also block.
   - Size = the smallest of: lose 0.5% of equity at the stop, half Kelly, half the equity (2 slots), free cash. Under Rp10,000: skip.
4. Hard limits in code: max 2 positions, no new trades for the rest of the UTC day after -2%, kill switch file.

Setup:

```bash
cp .env.example .env && chmod 600 .env    # then put your Command Code API key in LLM_API_KEY
uv run autotrader bot --tf 240             # 4h, logs in bot_240/
uv run autotrader bot --tf 60              # 1h in another tab, logs in bot_60/
touch bot_240/STOP                         # kill switch: no new trades (open positions are still managed)
```

Files in `bot_<tf>/`: `trades.csv` (every buy and sell with reason and P&L), `decisions.csv` (every skipped setup and why, including the AI's reason), `equity.csv`, `state.json`.

Backtest the bot rules first:

```bash
uv run autotrader screen --strategy tpsl --tf 240 --trials 13
uv run autotrader screen --strategy tpsl --tf 60 --days 365 --min-days 180 --trials 13
```

On Dec 2026 data both lost on almost every coin (1h: 13 of 14 coins negative, BTC -38% in a year; 4h: BTC -13.5% over 4 years while plain SMA made +186%). The Kelly filter means the bot will often refuse to trade. That is the filter working. Tight TP plus 0.3% fees per trade is a hard game. Paper-trade it next to `autotrader paper` (plain SMA) and compare after a few weeks.

The AI news filter cannot be backtested honestly (the model already knows what happened after old headlines). Judge it only on paper results, by reading `decisions.csv`.

---

## Step 7. Risk management

Rules that keep you in the game:
- Only put in money you can lose completely.
- Spot only, no leverage. `qtmath-check` prints a Kelly size above 1x; on spot that is capped at 1x anyway, and even half Kelly assumes your measured edge is exact. It is not.
- Decide in advance: "if the bot's drawdown passes X%, I stop it and investigate". Use the backtest max drawdown plus a margin.
- Never change parameters because of one bad week. That is curve fitting in real time.

Math: Level 1 (expectation, variance), Level 8 (Kelly, VaR, ES, drawdown), Level 6 (gambler's ruin).

---

## Step 8. Going live (not built yet, on purpose)

Only after paper trading behaves like the backtest. The live version needs:
- Indodax private API (`https://api.indodax.com/`, HMAC-SHA256 signed requests). Docs: https://github.com/btcid/indodax-official-api-docs
- API key with **Reading + Spot Trading only, never Withdrawal**. Indodax only offers IP restriction when withdrawal is enabled, so a trade-only key cannot be IP-locked: if it leaks, someone can trade your balance away (but not withdraw). Keep only the bot's budget on Indodax.
- No stop orders in the Indodax API: the bot must run 24/7 on a VPS, or open positions have no stop-loss.
- Keys in a `.env` file that is never committed to git.
- Limit orders or a slippage cap, a max order size, a daily loss limit, and a kill switch.
- Start with a small amount (e.g. Rp500,000) for a month.

Ask Devin to build `live.py` when you reach this step.

---

## Where AI fits

- Good: writing and reviewing bot code, running experiments, explaining results, doing the math through `qtmath` instead of guessing.
- Bad: asking a chatbot "will BTC go up?" and trading on the answer. LLMs do not predict prices.
- Optional: connect `qtmath` to your AI as an MCP server (`qtmath-mcp`, see the quant-trading-math README).

## Free courses

Khan Academy statistics and probability, 3Blue1Brown linear algebra, MIT OCW 18.S096. Read Level 1, 2, 8, 10 of quant-trading-math first; they matter most for this bot.
