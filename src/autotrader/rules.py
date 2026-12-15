"""AI bot trading rules: trend entry, take-profit set for a net target, stop-loss sized by volatility.

The same functions drive the backtest (`simulate`) and the live bot, so what you test is what runs.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .strategy import sma_cross

TAKER, MAKER = 0.002, 0.001  # Indodax spot: market orders pay taker, resting limit (the TP) pays maker


@dataclass
class Params:
    fast: int = 20
    slow: int = 50
    net_target: float = 0.02  # profit wanted after fees; spread is paid in the entry price
    sl_atr: float = 1.5       # stop distance in average true ranges
    min_sl: float = 0.01
    max_sl: float = 0.05      # skip coins too wild for a sane stop
    min_rr: float = 1.0       # skip setups where the stop is wider than the target
    spread: float = 0.002     # backtest only: assumed slippage per market order


def take_profit(p: Params) -> float:
    """Gross move needed so that, after taker entry + maker exit fees, profit is about net_target."""
    return p.net_target + TAKER + MAKER


def atr_pct(df: pd.DataFrame, n: int = 14) -> pd.Series:
    prev = df["close"].shift()
    tr = pd.concat([df["high"] - df["low"], (df["high"] - prev).abs(), (df["low"] - prev).abs()], axis=1).max(axis=1)
    return tr.rolling(n).mean() / df["close"]


def levels(df: pd.DataFrame, p: Params) -> pd.DataFrame:
    """Per closed candle: is there a new entry, and the TP/SL distances (fractions of the entry price)."""
    sl = (p.sl_atr * atr_pct(df)).clip(lower=p.min_sl)
    tp = take_profit(p)
    entry = (sma_cross(df["close"], p.fast, p.slow).diff() == 1) & (sl <= p.max_sl) & (tp / sl >= p.min_rr)
    return pd.DataFrame({"entry": entry, "tp": tp, "sl": sl})


def simulate(df: pd.DataFrame, p: Params) -> tuple[pd.DataFrame, list[float]]:
    """Backtest one coin. Buy at the next candle's open, then exit at TP (limit) or SL (market).

    If one candle touches both, assume the stop hit first. Returns per-candle results
    (same columns as backtest.run) and the net return of every closed trade.
    """
    lv = levels(df, p)
    o, h, l, c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))
    entries, sls, tp = lv["entry"].to_numpy(), lv["sl"].to_numpy(), take_profit(p)
    n = len(df)
    eq, pos, trades = np.empty(n), np.zeros(n), np.zeros(n)
    cash, i, trade_returns = 1.0, 0, []
    while i < n:
        eq[i] = cash
        if not entries[i] or i + 1 >= n:
            i += 1
            continue
        start, e = cash, i + 1
        fill = o[e] * (1 + p.spread)
        units = cash * (1 - TAKER) / fill
        tp_px, sl_px = fill * (1 + tp), fill * (1 - sls[i])
        trades[e] += 1
        for j in range(e, n):
            pos[j] = 1
            if l[j] <= sl_px:
                cash = units * min(sl_px, o[j]) * (1 - p.spread) * (1 - TAKER)
                break
            if h[j] >= tp_px:
                cash = units * max(tp_px, o[j]) * (1 - MAKER)
                break
            eq[j] = units * c[j]
        else:  # data ended with the trade still open: mark it at the last close
            cash = units * c[-1]
        eq[j], trades[j] = cash, trades[j] + 1
        trade_returns.append(cash / start - 1)
        i = j + 1
    res = pd.DataFrame({"close": df["close"], "position": pos, "trades": trades, "equity": eq}, index=df.index)
    res["ret"] = res["equity"].pct_change().fillna(res["equity"].iloc[0] - 1)
    return res, trade_returns


def win_stats(trade_returns: list[float]) -> tuple[float, float]:
    """Win rate and payoff ratio (average win / average loss) of closed trades."""
    r = np.asarray(trade_returns)
    wins, losses = r[r > 0], r[r <= 0]
    if len(wins) == 0 or len(losses) == 0 or losses.mean() == 0:
        return (len(wins) / len(r) if len(r) else 0.0), 1.0
    return len(wins) / len(r), wins.mean() / -losses.mean()
