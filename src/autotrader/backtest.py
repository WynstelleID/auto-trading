"""Vectorized long-only spot backtest."""

import pandas as pd

from .indodax import TAKER_FEE


def run(close: pd.Series, signal: pd.Series, fee: float = TAKER_FEE) -> pd.DataFrame:
    # The signal is known at a candle's close, so we only hold it from the next candle on.
    # Filling at that same close is slightly optimistic; paper trading shows the real spread.
    position = signal.shift(1).fillna(0)
    trades = position.diff().abs().fillna(position.iloc[0])
    ret = position * close.pct_change().fillna(0) - trades * fee
    return pd.DataFrame({"close": close, "position": position, "trades": trades, "ret": ret, "equity": (1 + ret).cumprod()})


def max_drawdown(equity: pd.Series) -> float:
    return float((equity / equity.cummax() - 1).min())


def daily_returns(res: pd.DataFrame) -> pd.Series:
    return (1 + res["ret"]).resample("1D").prod() - 1


def summary(res: pd.DataFrame) -> dict:
    hold = res["close"] / res["close"].iloc[0]
    return {
        "from": res.index[0].date(),
        "to": res.index[-1].date(),
        "strategy_return": res["equity"].iloc[-1] - 1,
        "strategy_max_drawdown": max_drawdown(res["equity"]),
        "buy_hold_return": hold.iloc[-1] - 1,
        "buy_hold_max_drawdown": max_drawdown(hold),
        "trades": int(res["trades"].sum()),
        "time_in_market": res["position"].mean(),
    }
