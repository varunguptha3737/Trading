"""Append every emitted signal to reports/trades_history.csv — the audit trail
used to measure the bot's real-world hit rate over time."""

import csv
import os
from datetime import datetime

import config

HISTORY = os.path.join(config.REPORTS_DIR, "trades_history.csv")

FIELDS = [
    "date", "symbol", "exchange", "direction", "current_price", "entry_price",
    "target_price", "stop_loss", "risk_reward", "confluence_score",
    "technical_confidence", "llm_verdict", "llm_confidence", "final_confidence",
    "timeframe", "holding_days", "news_sentiment", "event_risk",
    "strength", "weighted_score", "position_size", "risk_amount",
]


def _rotate_if_schema_changed() -> None:
    """A history file with an older column set is set aside, not corrupted."""
    if not os.path.exists(HISTORY):
        return
    with open(HISTORY, newline="") as f:
        header = f.readline().strip().split(",")
    if header != FIELDS:
        legacy = HISTORY.replace(".csv", "_legacy.csv")
        os.replace(HISTORY, legacy)


def append(signals: list) -> None:
    if not signals:
        return
    os.makedirs(config.REPORTS_DIR, exist_ok=True)
    _rotate_if_schema_changed()
    new_file = not os.path.exists(HISTORY)
    with open(HISTORY, "a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        if new_file:
            writer.writeheader()
        for s in signals:
            writer.writerow({
                "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "symbol": s.symbol, "exchange": s.exchange, "direction": s.direction,
                "current_price": s.current_price, "entry_price": s.entry_price,
                "target_price": s.target_price, "stop_loss": s.stop_loss,
                "risk_reward": s.risk_reward, "confluence_score": s.confluence_score,
                "technical_confidence": s.technical_confidence,
                "llm_verdict": s.llm_verdict, "llm_confidence": s.llm_confidence,
                "final_confidence": s.final_confidence, "timeframe": s.timeframe,
                "holding_days": s.holding_days,
                "news_sentiment": s.news_sentiment, "event_risk": s.event_risk or "",
                "strength": s.strength or "", "weighted_score": s.weighted_score,
                "position_size": s.position_size, "risk_amount": s.risk_amount,
            })
