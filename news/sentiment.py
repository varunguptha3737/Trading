"""Per-symbol news pipeline: headlines → catalyst tags → LLM sentiment score."""

from news import corporate_events, news_fetcher
from utils.logger import get_logger

log = get_logger("news.sentiment")


def analyze(symbol: str, use_llm: bool = True) -> dict:
    """Returns {"headlines": [...], "catalysts": [...], "sentiment": float|None,
    "summary": str|None, "event_risk": str|None}."""
    headlines = news_fetcher.fetch_headlines(symbol)
    catalysts = corporate_events.detect_catalysts(headlines)
    event_risk = corporate_events.upcoming_earnings(symbol)

    sentiment, summary = None, None
    if use_llm and headlines:
        from llm import validator

        scored = validator.score_news_sentiment(symbol, headlines)
        if scored:
            sentiment = float(scored["sentiment"])
            summary = scored.get("summary")

    if catalysts:
        log.info(f"{symbol}: catalysts {[c['catalyst'] for c in catalysts]}")
    return {
        "headlines": headlines,
        "catalysts": catalysts,
        "sentiment": sentiment,
        "summary": summary,
        "event_risk": event_risk,
    }
