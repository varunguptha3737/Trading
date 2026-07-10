"""Corporate event detection: upcoming earnings dates (event risk) and
catalyst keywords in headlines (order wins, results beats, dividends...)."""

import re
from datetime import datetime, timedelta, timezone

from utils.logger import get_logger

log = get_logger("news.events")

# keyword → catalyst tag; matched case-insensitively against headlines
CATALYST_PATTERNS = {
    r"\b(wins?|bags?|secures?|awarded)\b.*\b(order|contract|project|deal)\b": "ORDER_WIN",
    r"\b(order|contract|project)\b.*\b(win|won|bagged|secured)\b": "ORDER_WIN",
    r"\b(q[1-4]|quarterly|annual)\b.*\b(results?|earnings|profit)\b": "EARNINGS",
    r"\b(profit|revenue|net income)\b.*\b(jumps?|surges?|rises?|beats?|up \d)\b": "EARNINGS_BEAT",
    r"\b(profit|revenue)\b.*\b(falls?|drops?|declines?|misses?|down \d)\b": "EARNINGS_MISS",
    r"\bdividend\b": "DIVIDEND",
    r"\bbuyback\b": "BUYBACK",
    r"\b(merger|acquisition|acquires?|stake)\b": "M&A",
    r"\b(downgrade|downgraded)\b": "DOWNGRADE",
    r"\b(upgrade|upgraded|target price raised)\b": "UPGRADE",
    r"\b(probe|investigation|penalty|fine|fraud|default)\b": "REGULATORY_RISK",
    r"\b(new plant|capacity expansion|capex|foundation stone)\b": "EXPANSION",
}


def detect_catalysts(headlines: list[str]) -> list[dict]:
    """Tag each headline with catalyst types (e.g. BHEL 'wins project order' → ORDER_WIN)."""
    found = []
    for h in headlines:
        for pattern, tag in CATALYST_PATTERNS.items():
            if re.search(pattern, h, re.IGNORECASE):
                found.append({"catalyst": tag, "headline": h})
                break
    return found


def upcoming_earnings(symbol: str, within_days: int = 2) -> str | None:
    """Flag event risk if earnings are due within N days (don't hold through results)."""
    try:
        import yfinance as yf

        cal = yf.Ticker(symbol).calendar
        dates = cal.get("Earnings Date") if isinstance(cal, dict) else None
        if not dates:
            return None
        now = datetime.now(timezone.utc).date()
        for d in dates if isinstance(dates, list) else [dates]:
            d = d.date() if hasattr(d, "date") else d
            if now <= d <= now + timedelta(days=within_days):
                return f"EVENT RISK: earnings on {d} — avoid holding through results"
    except Exception as exc:
        log.debug(f"{symbol}: earnings calendar unavailable ({exc})")
    return None
