"""Run one strategy on many coins and judge the results as one big experiment.

Testing N coins is N trials: the best of 15 coins will look good by luck alone,
so every verdict is deflated by the total number of trials.
"""

import time

import pandas as pd
from qtmath.check import check_strategy

from . import backtest, indodax, rules
from .strategy import sma_cross

STABLECOINS = {"usdt", "usdc", "dai", "fdusd", "tusd", "busd", "idrt", "bidr"}


def candidates(min_volume: float, max_spread: float, top: int, tickers: dict | None = None) -> list[dict]:
    """Tradable IDR pairs: enough 24h volume, tight spread, not a stablecoin. Most liquid first."""
    rows = []
    for pair, t in (tickers or indodax.summaries()).items():
        coin, _, quote = pair.partition("_")
        if quote != "idr" or coin in STABLECOINS:
            continue
        bid, ask, vol = float(t["buy"]), float(t["sell"]), float(t.get("vol_idr", 0))
        if ask <= 0:
            continue
        spread = (ask - bid) / ask
        if vol >= min_volume and spread <= max_spread:
            rows.append({"symbol": f"{coin.upper()}IDR", "pair": pair, "coin": coin, "name": t.get("name", coin),
                         "vol_24h_idr": vol, "spread": spread})
    return sorted(rows, key=lambda r: -r["vol_24h_idr"])[:top]


def run(tf, days, fast, slow, fee, min_volume, max_spread, top, min_days, trials, strategy="sma", net_target=0.02):
    coins = candidates(min_volume, max_spread, top)
    print(f"{len(coins)} coins pass volume >= Rp{min_volume:,.0f} and spread <= {max_spread:.2%}; downloading {tf} candles...")
    indodax.DATA.mkdir(exist_ok=True)
    start = int(time.time() - days * 86400)
    rows, returns = [], {}
    for c in coins:
        try:
            df = indodax.candles(c["symbol"], tf, start=start)
        except RuntimeError:
            rows.append({**c, "verdict": "skipped: no candle data"})
            continue
        df.to_csv(indodax.data_file(c["symbol"], tf))
        row = {**c, "days": (df.index[-1] - df.index[0]).days}
        if row["days"] >= min_days:
            if strategy == "tpsl":
                res, _ = rules.simulate(df, rules.Params(fast=fast, slow=slow, net_target=net_target))
            else:
                res = backtest.run(df["close"], sma_cross(df["close"], fast, slow), fee)
            row.update(backtest.summary(res))
            returns[c["symbol"]] = backtest.daily_returns(res)
        rows.append(row)

    n_trials = max(1, len(returns) * trials)
    for row in rows:
        if row["symbol"] in returns:
            try:
                chk = check_strategy(returns[row["symbol"]].values, periods_per_year=365, n_trials=n_trials)
                row.update(sharpe=chk["sharpe"], verdict=chk["verdict"])
            except ValueError as e:  # e.g. no trades at all -> zero volatility
                row["verdict"] = f"no verdict: {e}"
        else:
            row.setdefault("verdict", f"skipped: under {min_days} days of history")

    table = pd.DataFrame(rows).set_index("symbol")
    for col in ["days", "trades"]:
        if col in table:
            table[col] = table[col].astype("Int64")
    table["vol_24h_idr"] = (table["vol_24h_idr"] / 1e9).map("{:.1f} bn".format)
    for col in ["spread", "strategy_return", "strategy_max_drawdown", "buy_hold_return", "buy_hold_max_drawdown"]:
        if col in table:
            table[col] = table[col].map(lambda v: "" if pd.isna(v) else f"{v:.1%}")
    cols = ["vol_24h_idr", "spread", "days", "strategy_return", "strategy_max_drawdown",
            "buy_hold_return", "buy_hold_max_drawdown", "trades", "sharpe", "verdict"]
    with pd.option_context("display.width", 250, "display.max_columns", None):
        print(table[[c for c in cols if c in table]].to_string(float_format="{:.2f}".format, na_rep=""))
    print(f"\nverdicts deflated for {n_trials} trials ({len(returns)} coins x {trials} setting(s)).")
    print("survivorship bias: only coins still listed and liquid today are tested; dead coins are invisible.")
