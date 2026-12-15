"""Paper trading: the real strategy on live Indodax prices, with fake money."""

import csv
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

from . import indodax
from .strategy import sma_cross


def rebalance(state: dict, want: int, bid: float, ask: float, fee: float) -> str | None:
    """Move the fake wallet to the target position at the live bid/ask. Returns the side traded."""
    if want and state["coin"] == 0:
        state["coin"], state["idr"] = state["idr"] * (1 - fee) / ask, 0.0
        return "buy"
    if not want and state["coin"] > 0:
        state["idr"], state["coin"] = state["coin"] * bid * (1 - fee), 0.0
        return "sell"
    return None


def _append(path: Path, row: dict):
    new = not path.exists()
    with path.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=row.keys())
        if new:
            w.writeheader()
        w.writerow(row)


def step(state: dict, out: Path, symbol: str, tf: str, fast: int, slow: int, fee: float):
    closed = indodax.closed_candles(symbol, tf, start=int(time.time() - (slow * 2 + 2) * indodax.TF_SECONDS[tf]))
    bar = closed.index[-1].isoformat()
    if state.get("last_bar") == bar:
        return
    want = int(sma_cross(closed["close"], fast, slow).iloc[-1])
    t = indodax.ticker(symbol.lower())
    side = rebalance(state, want, t["bid"], t["ask"], fee)
    equity = state["idr"] + state["coin"] * t["bid"]
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if side:
        _append(out / "trades.csv", {"time": stamp, "side": side, "bid": t["bid"], "ask": t["ask"], "equity": equity})
    _append(out / "equity.csv", {"bar": bar, "equity": equity})
    state["last_bar"] = bar
    (out / "state.json").write_text(json.dumps(state, indent=2))
    print(f"{stamp} bar={bar} target={want} trade={side or '-'} bid={t['bid']:,.0f} equity=Rp{equity:,.0f}", flush=True)


def run(symbol: str, tf: str, fast: int, slow: int, fee: float, start_idr: float, every: int, out: Path):
    out.mkdir(parents=True, exist_ok=True)
    state_file = out / "state.json"
    state = json.loads(state_file.read_text()) if state_file.exists() else {"idr": start_idr, "coin": 0.0}
    print(f"paper trading {symbol} tf={tf} sma {fast}/{slow}, state in {out}/ (Ctrl+C to stop)", flush=True)
    while True:
        try:
            step(state, out, symbol, tf, fast, slow, fee)
        except requests.RequestException as e:
            print(f"network error, retrying next loop: {e}", flush=True)
        time.sleep(every)
