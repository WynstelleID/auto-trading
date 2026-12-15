"""AI trading bot, paper money: screen coins, enter on rules, AI news veto, risk-based size, manage TP/SL.

Orders are simulated against live Indodax bid/ask. Live trading would replace only
`_buy` and `_sell` with real Indodax orders (not built yet, on purpose).

Hard limits live in code (Risk). The AI can only block a trade, never start one or resize it.
"""

import csv
import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import qtmath as qm
import requests

from . import indodax, news, rules, screen


@dataclass
class Risk:
    budget_idr: float = 1_000_000
    risk_per_trade: float = 0.005   # lose at most 0.5% of bot equity when a stop hits
    max_positions: int = 2
    daily_loss_limit: float = 0.02  # no new trades for the rest of the UTC day after -2%
    min_order_idr: float = 10_000   # Indodax minimum order
    min_history_trades: int = 10    # backtested trades needed before trusting the Kelly estimate
    lookback_days: int = 180


def position_size(equity: float, cash: float, sl: float, kelly: float, risk: Risk) -> float:
    """IDR to spend: the size that loses risk_per_trade at the stop, capped by half Kelly,
    an equal share per position slot, and free cash. 0 if below the exchange minimum."""
    size = min(equity * risk.risk_per_trade / sl, equity * max(kelly / 2, 0), equity / risk.max_positions, cash)
    return size if size >= risk.min_order_idr else 0.0


class Bot:
    def __init__(self, tf: str, out: Path, params: rules.Params, risk: Risk, top: int,
                 min_volume: float, max_spread: float, use_news: bool):
        self.tf, self.out, self.p, self.risk = tf, out, params, risk
        self.top, self.min_volume, self.max_spread, self.use_news = top, min_volume, max_spread, use_news
        out.mkdir(parents=True, exist_ok=True)
        f = out / "state.json"
        self.state = json.loads(f.read_text()) if f.exists() else {
            "cash": risk.budget_idr, "positions": {}, "day": None, "day_start_equity": risk.budget_idr, "last_scan_bar": None}

    def _log(self, kind: str, **row):
        row = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), **row}
        path = self.out / f"{kind}.csv"
        new = not path.exists()
        with path.open("a", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=row.keys())
            if new:
                w.writeheader()
            w.writerow(row)
        print(f"[{kind}] " + " ".join(f"{k}={v}" for k, v in row.items()), flush=True)

    def _save(self):
        (self.out / "state.json").write_text(json.dumps(self.state, indent=2))

    def equity(self, tickers: dict) -> float:
        pos = self.state["positions"].values()
        return self.state["cash"] + sum(p["qty"] * float(tickers.get(p["pair"], {}).get("buy", p["entry"])) for p in pos)

    def _buy(self, c: dict, idr: float, ask: float, tp: float, sl: float, why: str):
        qty = idr * (1 - rules.TAKER) / ask
        self.state["cash"] -= idr
        self.state["positions"][c["symbol"]] = {"pair": c["pair"], "qty": qty, "cost": idr, "entry": ask,
                                                "tp": ask * (1 + tp), "sl": ask * (1 - sl),
                                                "opened": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        self._log("trades", symbol=c["symbol"], side="buy", price=ask, idr=round(idr), pnl="", reason=why)
        self._save()

    def _sell(self, symbol: str, price: float, fee: float, why: str):
        p = self.state["positions"].pop(symbol)
        proceeds = p["qty"] * price * (1 - fee)
        self.state["cash"] += proceeds
        self._log("trades", symbol=symbol, side="sell", price=price, idr=round(proceeds),
                  pnl=f"{proceeds / p['cost'] - 1:.2%}", reason=why)
        self._save()

    def manage(self, tickers: dict):
        """Stop-loss is watched here because the Indodax API has no stop orders."""
        for symbol, p in list(self.state["positions"].items()):
            t = tickers.get(p["pair"])
            if not t:
                continue
            bid = float(t["buy"])
            if bid <= p["sl"]:
                self._sell(symbol, bid, rules.TAKER, "stop-loss")
            elif bid >= p["tp"]:
                self._sell(symbol, p["tp"], rules.MAKER, "take-profit (limit)")

    def _blocked(self, equity: float) -> str | None:
        if (self.out / "STOP").exists():
            return f"kill switch: {self.out}/STOP exists"
        if equity / self.state["day_start_equity"] - 1 <= -self.risk.daily_loss_limit:
            return f"daily loss limit {self.risk.daily_loss_limit:.0%} hit"
        if len(self.state["positions"]) >= self.risk.max_positions:
            return "all position slots used"
        return None

    def scan(self, tickers: dict, equity: float):
        if why := self._blocked(equity):
            self._log("decisions", symbol="-", action="no scan", reason=why)
            return
        heads = news.headlines() if self.use_news else []
        bar_sec = indodax.TF_SECONDS[self.tf]
        for c in screen.candidates(self.min_volume, self.max_spread, self.top, tickers):
            if len(self.state["positions"]) >= self.risk.max_positions:
                break
            if c["symbol"] in self.state["positions"]:
                continue
            try:
                recent = indodax.closed_candles(c["symbol"], self.tf, int(time.time() - (self.p.slow * 2 + 20) * bar_sec))
                lv = rules.levels(recent, self.p).iloc[-1]
                if not lv["entry"]:
                    continue
                hist = indodax.closed_candles(c["symbol"], self.tf, int(time.time() - self.risk.lookback_days * 86400))
            except RuntimeError:
                continue
            skip = lambda reason: self._log("decisions", symbol=c["symbol"], action="skip", reason=reason)
            _, trade_returns = rules.simulate(hist, self.p)
            if len(trade_returns) < self.risk.min_history_trades:
                skip(f"only {len(trade_returns)} backtested trades in {self.risk.lookback_days}d")
                continue
            win, payoff = rules.win_stats(trade_returns)
            kelly = qm.kelly_fraction(win, payoff)
            if kelly <= 0:
                skip(f"no backtested edge: win {win:.0%}, payoff {payoff:.2f}, kelly {kelly:.2f}")
                continue
            if self.use_news:
                vetoed, why = news.veto(c["coin"], c["name"], heads)
                if vetoed:
                    skip(f"AI news veto: {why}")
                    continue
            ask = indodax.ticker(c["coin"] + "idr")["ask"]
            idr = position_size(equity, self.state["cash"], lv["sl"], kelly, self.risk)
            if not idr:
                skip(f"size under Rp{self.risk.min_order_idr:,.0f} (kelly {kelly:.2f}, sl {lv['sl']:.1%})")
                continue
            self._buy(c, idr, ask, lv["tp"], lv["sl"],
                      f"sma cross, tp +{lv['tp']:.2%} sl -{lv['sl']:.2%}, win {win:.0%} payoff {payoff:.2f} kelly {kelly:.2f}")

    def step(self):
        tickers = indodax.summaries()
        self.manage(tickers)
        equity = self.equity(tickers)
        today = datetime.now(timezone.utc).date().isoformat()
        if self.state["day"] != today:
            self.state.update(day=today, day_start_equity=equity)
        bar = int(time.time() // indodax.TF_SECONDS[self.tf])
        if self.state["last_scan_bar"] != bar:
            self.state["last_scan_bar"] = bar
            self.scan(tickers, equity)
            self._log("equity", equity=round(self.equity(tickers)), cash=round(self.state["cash"]),
                      positions=",".join(self.state["positions"]) or "-")
        self._save()


def run(bot: Bot, every: int):
    print(f"AI bot (paper) tf={bot.tf} cash=Rp{bot.state['cash']:,.0f} news={'on' if bot.use_news else 'off'} "
          f"logs in {bot.out}/  stop new trades: touch {bot.out}/STOP  quit: Ctrl+C", flush=True)
    while True:
        try:
            bot.step()
        except (requests.RequestException, RuntimeError) as e:
            print(f"error, retrying next loop: {e}", flush=True)
        time.sleep(every)
