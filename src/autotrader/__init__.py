import argparse
import os
import time
from pathlib import Path

import pandas as pd

from . import backtest, bot, indodax, paper, rules, screen
from .indodax import data_file
from .strategy import sma_cross


def cmd_fetch(a):
    df = indodax.candles(a.symbol, a.tf, start=int(time.time() - a.days * 86400))
    indodax.DATA.mkdir(exist_ok=True)
    df.to_csv(data_file(a.symbol, a.tf))
    print(f"saved {len(df)} candles {df.index[0]} .. {df.index[-1]} to {data_file(a.symbol, a.tf)}")


def cmd_backtest(a):
    path = data_file(a.symbol, a.tf)
    if not path.exists():
        raise SystemExit(f"{path} missing, run: autotrader fetch --symbol {a.symbol} --tf {a.tf}")
    close = pd.read_csv(path, index_col=0, parse_dates=True)["close"].loc[a.start:a.end]
    res = backtest.run(close, sma_cross(close, a.fast, a.slow), a.fee)
    for k, v in backtest.summary(res).items():
        print(f"{k:>22}: {v:.2%}" if isinstance(v, float) else f"{k:>22}: {v}")
    out = Path("results")
    out.mkdir(exist_ok=True)
    returns_file = out / f"{a.symbol}_{a.tf}_sma{a.fast}_{a.slow}_daily_returns.csv"
    backtest.daily_returns(res).rename("ret").to_csv(returns_file)
    print(f"\nnext: uv run qtmath-check {returns_file} --column ret --periods 365 --trials <ideas you tried>")


def cmd_screen(a):
    screen.run(a.tf, a.days, a.fast, a.slow, a.fee, a.min_volume, a.max_spread, a.top, a.min_days, a.trials,
               a.strategy, a.net_target)


def cmd_bot(a):
    use_news = not a.no_news
    if use_news and not os.environ.get("LLM_API_KEY"):
        raise SystemExit("LLM_API_KEY missing: put it in .env (see .env.example) or run with --no-news")
    params = rules.Params(fast=a.fast, slow=a.slow, net_target=a.net_target)
    b = bot.Bot(a.tf, Path(a.out or f"bot_{a.tf}"), params, bot.Risk(budget_idr=a.budget),
                a.top, a.min_volume, a.max_spread, use_news)
    bot.run(b, a.every)


def _load_env(path: Path = Path(".env")):
    """Read KEY=value lines from .env into the environment (real env vars win)."""
    if path.exists():
        for line in path.read_text().splitlines():
            key, sep, value = line.partition("=")
            if sep and not key.strip().startswith("#"):
                os.environ.setdefault(key.strip(), value.strip().strip('"'))


def cmd_paper(a):
    paper.run(a.symbol, a.tf, a.fast, a.slow, a.fee, a.start_idr, a.every, Path(a.out))


def main() -> None:
    p = argparse.ArgumentParser(prog="autotrader", description="Indodax spot bot: fetch, backtest, paper trade")
    sub = p.add_subparsers(required=True)

    def add(name, fn, help):
        s = sub.add_parser(name, help=help)
        s.add_argument("--symbol", default="BTCIDR")
        s.add_argument("--tf", default="240", choices=indodax.TF_SECONDS, help="candle size: 60=1h, 240=4h, 1D=1 day")
        s.set_defaults(fn=fn)
        return s

    add("fetch", cmd_fetch, "download candles to data/").add_argument("--days", type=int, default=1500)
    for name, fn, help in [("backtest", cmd_backtest, "test the strategy on saved candles"),
                           ("screen", cmd_screen, "backtest the strategy on the most liquid IDR coins"),
                           ("bot", cmd_bot, "AI bot, paper money: screen, news veto, TP/SL, risk limits"),
                           ("paper", cmd_paper, "run the strategy live with fake money")]:
        s = add(name, fn, help)
        s.add_argument("--fast", type=int, default=20)
        s.add_argument("--slow", type=int, default=50)
        s.add_argument("--fee", type=float, default=indodax.TAKER_FEE, help="cost per trade, decimal")
    sub.choices["backtest"].add_argument("--start", help="first date, e.g. 2023-01-01")
    sub.choices["backtest"].add_argument("--end", help="last date, e.g. 2024-12-31")
    for sc in (sub.choices["screen"], sub.choices["bot"]):
        sc.add_argument("--top", type=int, default=15, help="how many coins, most liquid first")
        sc.add_argument("--min-volume", type=float, default=1e9, help="min 24h volume in IDR")
        sc.add_argument("--max-spread", type=float, default=0.005, help="max (ask-bid)/ask, decimal")
        sc.add_argument("--net-target", type=float, default=0.02, help="take-profit after fees, decimal (tpsl/bot)")
    sc = sub.choices["screen"]
    sc.add_argument("--days", type=int, default=1500, help="history to download per coin")
    sc.add_argument("--min-days", type=int, default=365, help="skip coins with less history")
    sc.add_argument("--trials", type=int, default=1, help="strategy settings you tried before this one")
    sc.add_argument("--strategy", choices=["sma", "tpsl"], default="sma", help="tpsl = the AI bot's TP/SL rules")
    b = sub.choices["bot"]
    b.add_argument("--budget", type=float, default=1_000_000, help="fake IDR the bot may use (first run only)")
    b.add_argument("--every", type=int, default=30, help="seconds between TP/SL checks")
    b.add_argument("--out", help="folder for state and logs (default bot_<tf>)")
    b.add_argument("--no-news", action="store_true", help="run without the AI news filter")
    sub.choices["paper"].add_argument("--start-idr", type=float, default=10_000_000)
    sub.choices["paper"].add_argument("--every", type=int, default=60, help="seconds between checks")
    sub.choices["paper"].add_argument("--out", default="paper")

    _load_env()
    a = p.parse_args()
    a.fn(a)
