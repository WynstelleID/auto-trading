"""Indodax public market data. No API key needed."""

import time
from pathlib import Path

import pandas as pd
import requests

BASE = "https://indodax.com"
TAKER_FEE = 0.002  # 0.2%, from /api/pairs "trade_fee_percent_taker". Re-check before going live.
TF_SECONDS = {"60": 3600, "240": 14400, "1D": 86400}
BARS_PER_REQUEST = 600  # the chart endpoint returns at most ~649 bars per call
DATA = Path("data")


def data_file(symbol: str, tf: str) -> Path:
    return DATA / f"{symbol}_{tf}.csv"


def _get(path: str, **params):
    r = requests.get(f"{BASE}{path}", params=params, timeout=15)
    r.raise_for_status()
    return r.json()


def candles(symbol: str = "BTCIDR", tf: str = "240", start: int | None = None, end: int | None = None) -> pd.DataFrame:
    """OHLCV candles, oldest first, indexed by candle open time (UTC).

    Uses the chart endpoint behind indodax.com's TradingView charts. It is not in the
    official API docs, so it may change without notice.
    """
    end = int(end or time.time())
    start = int(start or end - 365 * 86400)
    step = TF_SECONDS[tf] * BARS_PER_REQUEST
    rows = []
    for t in range(start, end, step):
        rows += _get("/tradingview/history_v2", symbol=symbol, tf=tf, **{"from": t, "to": min(t + step, end)})
        time.sleep(0.4)  # stay well under the public rate limit
    if not rows:
        raise RuntimeError(f"no candles for {symbol} tf={tf}")
    df = pd.DataFrame(rows).drop_duplicates("Time").sort_values("Time")
    df.index = pd.to_datetime(df.pop("Time"), unit="s", utc=True)
    df.columns = df.columns.str.lower()
    return df.astype(float)


def closed_candles(symbol: str, tf: str, start: int) -> pd.DataFrame:
    """Candles from `start` until now, without the still-forming last candle."""
    now, sec = time.time(), TF_SECONDS[tf]
    df = candles(symbol, tf, start=start, end=int(now))
    return df[df.index.map(lambda t: t.timestamp() + sec <= now)]


def ticker(pair: str = "btcidr") -> dict:
    """Best bid (you sell here) and best ask (you buy here)."""
    t = _get(f"/api/ticker/{pair}")["ticker"]
    return {"bid": float(t["buy"]), "ask": float(t["sell"]), "last": float(t["last"])}


def summaries() -> dict:
    """24h stats for every pair, keyed like "btc_idr": vol_idr, buy (bid), sell (ask), last."""
    return _get("/api/summaries")["tickers"]
