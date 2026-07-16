"""Entry point: fetch data → weighted confluence signals → news analysis →
LLM validation → tiered emission (STRONG / MODERATE) → terminal report +
JSON + CSV history.

Usage:
    python main.py                          # full watchlist, LLM on
    python main.py --symbol HDFCBANK.NS     # single symbol
    python main.py --no-llm                 # technical-only fast mode
    python main.py --no-news                # skip news fetching
"""

import argparse
from datetime import datetime

import config
from analysis import signal_generator
from data import fetcher
from output import formatter, trade_log
from utils.logger import get_logger

log = get_logger("main")


def run(symbols: list[str] | None = None, use_llm: bool = True, use_news: bool = True) -> list:
    watchlist = symbols or config.FULL_WATCHLIST
    log.info(f"analysis run started — {len(watchlist)} symbols, llm={use_llm}, news={use_news}")

    regime = fetcher.get_nifty_regime()
    log.info(f"Nifty market regime: {regime}")

    data = fetcher.fetch_all(watchlist)
    candidates, near_misses = [], []
    for symbol, df in data.items():
        try:
            sig, rejection = signal_generator.generate_ex(symbol, df, regime)
        except Exception as exc:
            log.error(f"{symbol}: signal generation failed: {exc}", exc_info=True)
            continue
        if sig:
            log.info(f"{symbol}: candidate {sig.direction} (weighted {sig.weighted_score:+.2f}, "
                     f"tech {sig.technical_confidence}%)")
            candidates.append(sig)
        elif rejection and rejection.gate in ("confluence", "risk_reward"):
            near_misses.append(rejection)

    signals = []
    for sig in candidates:
        headlines, catalysts, event_risk = [], [], None
        if use_news:
            from news import sentiment as news_sentiment

            info = news_sentiment.analyze(sig.symbol, use_llm=use_llm)
            headlines = info["headlines"]
            catalysts = info["catalysts"]
            event_risk = info["event_risk"]
            sig.news_sentiment = info["sentiment"]
            sig.news_catalysts = catalysts
            sig.event_risk = event_risk

        if use_llm:
            from llm import validator

            sig = validator.validate(sig, regime, headlines, catalysts, event_risk)
            if sig is None:  # LLM rejected or news conflicted
                continue
        # In TA-only mode final confidence == technical confidence

        sig.strength = signal_generator.assign_strength(sig)
        if sig.strength:
            sig.timestamp = datetime.now().isoformat()
            signals.append(sig)
        else:
            log.info(f"{sig.symbol}: final confidence {sig.final_confidence}% "
                     f"below the {config.MIN_CONFIDENCE_MODERATE:.0f}% MODERATE tier")
            near_misses.append(signal_generator.Rejection(
                sig.symbol, "confidence",
                f"final {sig.final_confidence:.0f}% < {config.MIN_CONFIDENCE_MODERATE:.0f}%",
                sig.direction, sig.final_confidence,
            ))

    signals.sort(key=lambda s: (s.strength != "STRONG", -s.final_confidence))
    formatter.print_signals(signals, regime)
    formatter.print_near_misses(near_misses)
    if signals:
        path = formatter.save_json(signals)
        trade_log.append(signals)
        log.info(f"saved {len(signals)} signal(s) to {path}")
    return signals


def main():
    parser = argparse.ArgumentParser(description="Gold MCX + Indian stock market signal bot")
    parser.add_argument("--symbol", action="append", help="analyze specific symbol(s) only")
    parser.add_argument("--no-llm", action="store_true", help="skip LLM validation")
    parser.add_argument("--no-news", action="store_true", help="skip news fetching")
    args = parser.parse_args()
    run(symbols=args.symbol, use_llm=not args.no_llm, use_news=not args.no_news)


if __name__ == "__main__":
    main()
