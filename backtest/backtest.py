"""Historical backtest of the exact same confluence engine (TA-only — no LLM
on historical bars). Answers: 'how has this signal logic actually performed?'

Because generate() now embeds the weighted-confidence gate, the backtest runs
the same technical pipeline production uses. A rejection histogram shows which
gate filtered how many bars, and --all sweeps the whole watchlist.

Usage:
    python -m backtest.backtest --symbol HDFCBANK.NS --period 2y
    python -m backtest.backtest --symbol GC=F --period 2y --min-confidence 60
    python -m backtest.backtest --all --period 2y
"""

import argparse
from collections import Counter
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
    tier: str         # STRONG | MODERATE (from technical confidence alone)
    entry: float
    exit_price: float
    exit_reason: str  # TARGET | STOP | TIME
    pnl_r: float      # profit in R multiples (risk units)


def simulate(symbol: str, period: str = "2y") -> tuple[list[Trade], int, Counter]:
    df = fetcher.fetch_ohlcv(symbol, period=period, use_cache=False)
    if df is None:
        raise SystemExit(f"no data for {symbol}")

    trades: list[Trade] = []
    rejections: Counter = Counter()
    signals_seen = 0
    i = config.MIN_CANDLES_REQUIRED
    while i < len(df) - 1:
        window = df.iloc[:i]
        sig, rejection = signal_generator.generate_ex(symbol, window, regime="NEUTRAL")
        if sig is None:
            rejections[rejection.gate if rejection else "unknown"] += 1
            i += 1
            continue
        signals_seen += 1
        tier = "STRONG" if sig.technical_confidence >= config.MIN_CONFIDENCE_STRONG else "MODERATE"

        # Fill at next bar's open (no look-ahead), keep the structure-derived distances
        fill = float(df["Open"].iloc[i])
        risk = abs(sig.entry_price - sig.stop_loss)
        target_dist = abs(sig.target_price - sig.entry_price)
        if sig.direction == "BUY":
            stop, target = fill - risk, fill + target_dist
        else:
            stop, target = fill + risk, fill - target_dist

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
            date=str(df.index[i])[:10], direction=sig.direction, tier=tier, entry=round(fill, 2),
            exit_price=round(exit_price, 2), exit_reason=reason, pnl_r=round(pnl_r, 2),
        ))
        i = exit_bar + 1  # one position at a time
    return trades, signals_seen, rejections


def _stats(trades: list[Trade]) -> dict:
    pnl = pd.Series([t.pnl_r for t in trades])
    wins, losses = pnl[pnl > 0], pnl[pnl <= 0]
    equity = pnl.cumsum()
    return {
        "trades": len(trades),
        "win_rate": len(wins) / len(trades) * 100 if trades else 0.0,
        "total_r": pnl.sum(),
        "profit_factor": wins.sum() / abs(losses.sum()) if losses.sum() != 0 else float("inf"),
        "max_dd": (equity - equity.cummax()).min() if trades else 0.0,
    }


def report(symbol: str, trades: list[Trade], rejections: Counter | None = None) -> None:
    if rejections:
        rej = Table(title=f"Why bars produced no signal — {symbol}", border_style="dim")
        rej.add_column("Gate")
        rej.add_column("Bars", justify="right")
        for gate, count in rejections.most_common():
            rej.add_row(gate, str(count))
        console.print(rej)

    if not trades:
        console.print(f"[yellow]{symbol}: no signals fired in this period.[/yellow]")
        return
    pnl = pd.Series([t.pnl_r for t in trades])
    wins = pnl[pnl > 0]
    losses = pnl[pnl <= 0]
    s = _stats(trades)

    t = Table(title=f"Backtest — {symbol} ({len(trades)} trades)")
    t.add_column("Metric")
    t.add_column("Value", justify="right")
    t.add_row("Win rate", f"{s['win_rate']:.1f}%")
    t.add_row("Total P&L (R units)", f"{s['total_r']:+.2f}R")
    t.add_row("Avg win / avg loss", f"{wins.mean() if len(wins) else 0:.2f}R / {losses.mean() if len(losses) else 0:.2f}R")
    t.add_row("Profit factor", f"{s['profit_factor']:.2f}")
    t.add_row("Max drawdown", f"{s['max_dd']:.2f}R")
    t.add_row("Exits", f"target {sum(1 for x in trades if x.exit_reason == 'TARGET')}, "
                       f"stop {sum(1 for x in trades if x.exit_reason == 'STOP')}, "
                       f"time {sum(1 for x in trades if x.exit_reason == 'TIME')}")
    for tier in ("STRONG", "MODERATE"):
        sub = [x for x in trades if x.tier == tier]
        if sub:
            st = _stats(sub)
            t.add_row(f"{tier} tier", f"{st['trades']} trades, {st['win_rate']:.0f}% win, {st['total_r']:+.1f}R")
    console.print(t)

    detail = Table(title="Trades")
    for col in ["Date", "Dir", "Tier", "Entry", "Exit", "Reason", "P&L (R)"]:
        detail.add_column(col)
    for tr in trades:
        color = "green" if tr.pnl_r > 0 else "red"
        detail.add_row(tr.date, tr.direction, tr.tier, f"{tr.entry:,.2f}", f"{tr.exit_price:,.2f}",
                       tr.exit_reason, f"[{color}]{tr.pnl_r:+.2f}[/{color}]")
    console.print(detail)


def run_all(period: str) -> None:
    """Sweep the full watchlist and print an aggregate table."""
    agg = Table(title=f"Backtest — full watchlist ({period})")
    for col in ["Symbol", "Trades", "Win rate", "Total R", "Profit factor", "Max DD"]:
        agg.add_column(col, justify="right")
    all_trades: list[Trade] = []
    total_rejections: Counter = Counter()
    for sym in config.FULL_WATCHLIST:
        try:
            trades, _, rejections = simulate(sym, period)
        except SystemExit:
            log.warning(f"{sym}: no data, skipped")
            continue
        except Exception as exc:
            log.error(f"{sym}: backtest failed: {exc}")
            continue
        total_rejections.update(rejections)
        all_trades.extend(trades)
        s = _stats(trades)
        agg.add_row(sym, str(s["trades"]), f"{s['win_rate']:.0f}%", f"{s['total_r']:+.1f}",
                    f"{s['profit_factor']:.2f}" if s["trades"] else "—", f"{s['max_dd']:.1f}")
    if all_trades:
        s = _stats(all_trades)
        agg.add_row("[bold]TOTAL[/bold]", str(s["trades"]), f"{s['win_rate']:.0f}%",
                    f"{s['total_r']:+.1f}", f"{s['profit_factor']:.2f}", "—")
    console.print(agg)
    for tier in ("STRONG", "MODERATE"):
        sub = [x for x in all_trades if x.tier == tier]
        if sub:
            st = _stats(sub)
            console.print(f"  {tier}: {st['trades']} trades, {st['win_rate']:.0f}% win rate, "
                          f"{st['total_r']:+.1f}R, PF {st['profit_factor']:.2f}")
    if total_rejections:
        console.print(f"  Rejection histogram: {dict(total_rejections.most_common())}")


def main():
    parser = argparse.ArgumentParser(description="Backtest the confluence engine")
    parser.add_argument("--symbol")
    parser.add_argument("--all", action="store_true", help="backtest the entire watchlist")
    parser.add_argument("--period", default="2y")
    parser.add_argument("--min-confidence", type=float, default=None,
                        help="override MIN_CONFIDENCE_MODERATE for this run")
    args = parser.parse_args()
    if not args.symbol and not args.all:
        parser.error("provide --symbol or --all")
    if args.min_confidence:
        config.MIN_CONFIDENCE_MODERATE = args.min_confidence
    if args.all:
        run_all(args.period)
        return
    trades, seen, rejections = simulate(args.symbol, args.period)
    log.info(f"{args.symbol}: {seen} signals generated over {args.period}")
    report(args.symbol, trades, rejections)


if __name__ == "__main__":
    main()
