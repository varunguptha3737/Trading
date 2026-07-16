"""Terminal output (rich tables) + JSON report files under reports/."""

import json
import os
from dataclasses import asdict
from datetime import datetime

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

import config

console = Console()


def _strength_cell(strength: str | None) -> str:
    if strength == "STRONG":
        return "[bold green]STRONG[/bold green]"
    if strength == "MODERATE":
        return "[yellow]MODERATE[/yellow]"
    return "—"


def print_signals(signals: list, regime: str) -> None:
    today = datetime.now().strftime("%Y-%m-%d %H:%M")
    if not signals:
        console.print(Panel(
            f"[yellow]No signals today.[/yellow]\n"
            f"Nothing cleared the MODERATE tier "
            f"(weighted indicator agreement ≥{config.MIN_CONFIDENCE_MODERATE:.0f}% "
            f"plus trend, volatility and risk-reward gates).\n"
            f"Discipline > activity: no signal IS a signal.",
            title=f"TRADING SIGNALS — {today} | Nifty regime: {regime}",
        ))
        return

    table = Table(title=f"TRADING SIGNALS — {today} | Nifty regime: {regime}")
    for col in ["Symbol", "Exch", "Dir", "Strength", "Price", "Entry", "Target", "Stop", "R:R",
                "Conf%", "Qty", "Risk ₹", "TF", "Hold", "LLM", "News"]:
        table.add_column(col)
    for s in signals:
        news = f"{s.news_sentiment:+.0f}" if s.news_sentiment is not None else "—"
        color = "green" if s.direction == "BUY" else "red"
        table.add_row(
            s.symbol, s.exchange, f"[{color}]{s.direction}[/{color}]", _strength_cell(s.strength),
            f"{s.current_price:,.2f}", f"{s.entry_price:,.2f}", f"{s.target_price:,.2f}",
            f"{s.stop_loss:,.2f}", f"1:{s.risk_reward:.1f}",
            f"{s.final_confidence:.1f}",
            f"{s.position_size:,}" if s.position_size else "—",
            f"{s.risk_amount:,.0f}" if s.risk_amount else "—",
            s.timeframe, s.holding_days, s.llm_verdict or "—", news,
        )
    console.print(table)

    for s in signals:
        detail = "\n".join(f"  {name:<12} {msg}" for name, msg in s.indicator_details.items())
        body = (
            f"[bold]{s.direction} {s.symbol}[/bold] ({s.exchange}) — {_strength_cell(s.strength)}, "
            f"{s.timeframe}, hold {s.holding_days}\n"
            f"Entry {s.entry_price:,.2f} | Target {s.target_price:,.2f} | SL {s.stop_loss:,.2f} "
            f"| R:R 1:{s.risk_reward:.1f}\n"
            f"Size {s.position_size or '—'} @ risk ₹{s.risk_amount or 0:,.0f} "
            f"({config.RISK_PER_TRADE_PCT}% of ₹{config.CAPITAL:,.0f})\n"
            f"Agreement {s.confluence_score}/8 indicators (weighted {s.weighted_score:+.2f}) "
            f"| Technical {s.technical_confidence:.1f}% "
            f"| Final [bold]{s.final_confidence:.1f}%[/bold]\n\n{detail}\n"
        )
        if s.llm_reasoning:
            body += f"\n[cyan]LLM ({s.llm_verdict}, {s.llm_confidence:.0f}%):[/cyan] {s.llm_reasoning}"
        if s.macro_risks:
            body += f"\n[yellow]Risks:[/yellow] {'; '.join(s.macro_risks)}"
        if s.news_catalysts:
            tags = ", ".join(sorted({c["catalyst"] for c in s.news_catalysts}))
            body += f"\n[magenta]Catalysts:[/magenta] {tags}"
        if s.event_risk:
            body += f"\n[red bold]{s.event_risk}[/red bold]"
        console.print(Panel(body, border_style="green" if s.direction == "BUY" else "red"))


def print_near_misses(rejections: list) -> None:
    """Setups that almost fired — so a quiet day is explainable, not a blank wall."""
    if not rejections:
        return
    table = Table(title=f"Near misses ({len(rejections)})", border_style="dim")
    for col in ["Symbol", "Dir", "Tech%", "Rejected because"]:
        table.add_column(col)
    for r in sorted(rejections, key=lambda x: -(x.tech_confidence or 0)):
        table.add_row(
            r.symbol,
            r.direction or "—",
            f"{r.tech_confidence:.0f}" if r.tech_confidence is not None else "—",
            r.detail,
        )
    console.print(table)


def save_json(signals: list) -> str:
    os.makedirs(config.REPORTS_DIR, exist_ok=True)
    path = os.path.join(config.REPORTS_DIR, f"signals_{datetime.now():%Y-%m-%d_%H%M}.json")
    with open(path, "w") as f:
        json.dump([asdict(s) for s in signals], f, indent=2, default=str)
    return path
