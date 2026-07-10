"""Historical backtest of the exact same confluence engine (TA-only — no LLM
on historical bars). Answers: 'how has this signal logic actually performed?'

Usage:
    python -m backtest.backtest --symbol HDFCBANK.NS --period 2y
    python -m backtest.backtest --symbol GC=F --period 2y --min-confluence 7
"""

import argparse
from dataclasses import dataclass

import pandas as pd
from rich.console import Console
from rich.table import Table

import config
from analysis import signal_generator
from data import fetcher
from utils.logger import get_logger

log = get_logger("backtest")
console = Console()

MAX_HOLD_BARS = 15  # exit at market if neither target nor stop hits


@dataclass
class Trade:
    date: str
    direction: str
    entry: float
    exit_price: float
    exit_reason: str  # TARGET | STOP | TIME
    pnl_r: float      # profit in R multiples (risk units)


def simulate(symbol: str, period: str = "2y") -> tuple[list[Trade], int]:
    df = fetcher.fetch_ohlcv(symbol, period=period, use_cache=False)
    if df is None:
        raise SystemExit(f"no data for {symbol}")

    trades: list[Trade] = []
    signals_seen = 0
    i = config.MIN_CANDLES_REQUIRED
    while i < len(df) - 1:
        window = df.iloc[:i]
        sig = signal_generator.generate(symbol, window, regime="NEUTRAL")
        if sig is None:
            i += 1
            continue
        signals_seen += 1

        # Fill at next bar's open (no look-ahead), keep ATR-based distances
        fill = float(df["Open"].iloc[i])
        risk = abs(sig.entry_price - sig.stop_loss)
        if sig.direction == "BUY":
            stop, target = fill - risk, fill + risk * sig.risk_reward
        else:
            stop, target = fill + risk, fill - risk * sig.risk_reward

        exit_price, reason, exit_bar = None, "TIME", min(i + MAX_HOLD_BARS, len(df) - 1)
        for j in range(i, exit_bar + 1):
            hi, lo = float(df["High"].iloc[j]), float(df["Low"].iloc[j])
            if sig.direction == "BUY":
                if lo <= stop:            # conservative: stop checked first
                    exit_price, reason, exit_bar = stop, "STOP", j
                    break
                if hi >= target:
                    exit_price, reason, exit_bar = target, "TARGET", j
                    break
            else:
                if hi >= stop:
                    exit_price, reason, exit_bar = stop, "STOP", j
                    break
                if lo <= target:
                    exit_price, reason, exit_bar = target, "TARGET", j
                    break
        if exit_price is None:
            exit_price = float(df["Close"].iloc[exit_bar])

        sign = 1 if sig.direction == "BUY" else -1
        pnl_r = sign * (exit_price - fill) / risk if risk > 0 else 0.0
        trades.append(Trade(
            date=str(df.index[i])[:10], direction=sig.direction, entry=round(fill, 2),
            exit_price=round(exit_price, 2), exit_reason=reason, pnl_r=round(pnl_r, 2),
        ))
        i = exit_bar + 1  # one position at a time
    return trades, signals_seen


def report(symbol: str, trades: list[Trade]) -> None:
    if not trades:
        console.print(f"[yellow]{symbol}: no signals fired in this period — "
                      "the filter is strict by design.[/yellow]")
        return
    pnl = pd.Series([t.pnl_r for t in trades])
    wins = pnl[pnl > 0]
    losses = pnl[pnl <= 0]
    equity = pnl.cumsum()
    drawdown = (equity - equity.cummax()).min()
    profit_factor = wins.sum() / abs(losses.sum()) if losses.sum() != 0 else float("inf")

    t = Table(title=f"Backtest — {symbol} ({len(trades)} trades)")
    t.add_column("Metric")
    t.add_column("Value", justify="right")
    t.add_row("Win rate", f"{len(wins) / len(trades) * 100:.1f}%")
    t.add_row("Total P&L (R units)", f"{pnl.sum():+.2f}R")
    t.add_row("Avg win / avg loss", f"{wins.mean() if len(wins) else 0:.2f}R / {losses.mean() if len(losses) else 0:.2f}R")
    t.add_row("Profit factor", f"{profit_factor:.2f}")
    t.add_row("Max drawdown", f"{drawdown:.2f}R")
    t.add_row("Exits", f"target {sum(1 for x in trades if x.exit_reason == 'TARGET')}, "
                       f"stop {sum(1 for x in trades if x.exit_reason == 'STOP')}, "
                       f"time {sum(1 for x in trades if x.exit_reason == 'TIME')}")
    console.print(t)

    detail = Table(title="Trades")
    for col in ["Date", "Dir", "Entry", "Exit", "Reason", "P&L (R)"]:
        detail.add_column(col)
    for tr in trades:
        color = "green" if tr.pnl_r > 0 else "red"
        detail.add_row(tr.date, tr.direction, f"{tr.entry:,.2f}", f"{tr.exit_price:,.2f}",
                       tr.exit_reason, f"[{color}]{tr.pnl_r:+.2f}[/{color}]")
    console.print(detail)


def main():
    parser = argparse.ArgumentParser(description="Backtest the confluence engine")
    parser.add_argument("--symbol", required=True)
    parser.add_argument("--period", default="2y")
    parser.add_argument("--min-confluence", type=int, default=None,
                        help="override MIN_CONFLUENCE_SCORE for this run")
    args = parser.parse_args()
    if args.min_confluence:
        config.MIN_CONFLUENCE_SCORE = args.min_confluence
    trades, seen = simulate(args.symbol, args.period)
    log.info(f"{args.symbol}: {seen} signals generated over {args.period}")
    report(args.symbol, trades)


if __name__ == "__main__":
    main()
