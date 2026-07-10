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


def print_signals(signals: list, regime: str) -> None:
    today = datetime.now().strftime("%Y-%m-%d %H:%M")
    if not signals:
        console.print(Panel(
            f"[yellow]No high-conviction signals today.[/yellow]\n"
            f"The bot only trades when ≥{config.MIN_CONFLUENCE_SCORE}/9 indicators align "
            f"and confidence ≥{config.MIN_CONFIDENCE_PCT:.0f}%.\n"
            f"Discipline > activity: no signal IS a signal.",
            title=f"TRADING SIGNALS — {today} | Nifty regime: {regime}",
        ))
        return

    table = Table(title=f"TRADING SIGNALS — {today} | Nifty regime: {regime}")
    for col in ["Symbol", "Exch", "Dir", "Price", "Entry", "Target", "Stop", "R:R",
                "Confl", "Conf%", "TF", "Hold", "LLM", "News"]:
        table.add_column(col)
    for s in signals:
        news = f"{s.news_sentiment:+.0f}" if s.news_sentiment is not None else "—"
        color = "green" if s.direction == "BUY" else "red"
        table.add_row(
            s.symbol, s.exchange, f"[{color}]{s.direction}[/{color}]",
            f"{s.current_price:,.2f}", f"{s.entry_price:,.2f}", f"{s.target_price:,.2f}",
            f"{s.stop_loss:,.2f}", f"1:{s.risk_reward:.1f}", f"{s.confluence_score}/9",
            f"{s.final_confidence:.1f}", s.timeframe, s.holding_days, s.llm_verdict or "—", news,
        )
    console.print(table)

    for s in signals:
        detail = "\n".join(f"  {name:<12} {msg}" for name, msg in s.indicator_details.items())
        body = (
            f"[bold]{s.direction} {s.symbol}[/bold] ({s.exchange}) — {s.timeframe}, hold {s.holding_days}\n"
            f"Entry {s.entry_price:,.2f} | Target {s.target_price:,.2f} | SL {s.stop_loss:,.2f} "
            f"| R:R 1:{s.risk_reward:.1f}\n"
            f"Confluence {s.confluence_score}/9 | Technical {s.technical_confidence:.1f}% "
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


def save_json(signals: list) -> str:
    os.makedirs(config.REPORTS_DIR, exist_ok=True)
    path = os.path.join(config.REPORTS_DIR, f"signals_{datetime.now():%Y-%m-%d_%H%M}.json")
    with open(path, "w") as f:
        json.dump([asdict(s) for s in signals], f, indent=2, default=str)
    return path
