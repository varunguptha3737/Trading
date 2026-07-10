# Gold MCX + Indian Stock Market Signal Bot

Daily high-conviction trade signals for **Gold (MCX/COMEX)** and **NSE stocks**, built on a
9-indicator confluence engine, news-catalyst detection, and free-LLM validation via
OpenRouter/Groq. **Signal-only** — no auto-execution; you place trades manually.

## How it decides

A signal is emitted only when **all** gates pass:

1. **ADX > 25** — market is actually trending (ranging markets are skipped)
2. **≥ 7 of 9 indicators agree** — RSI, MACD, Bollinger %B, EMA 20/50/200 alignment,
   volume/OBV, ADX direction, ATR feasibility, pivot support/resistance, stochastic
3. **Nifty regime filter** — no BUYs on stocks while the index is below its EMA-50/200 (and vice versa)
4. **Risk-reward ≥ 1:2** — stop at 1.5×ATR, target at 3×ATR
5. **News check** — Google News + yfinance headlines, catalyst tags (ORDER_WIN,
   EARNINGS_BEAT, …), earnings-date event risk; conflicting news blocks the signal
6. **LLM validation** — a free OpenRouter/Groq model reviews the full thesis;
   an explicit REJECT kills the signal
7. **Final confidence ≥ 90%** — blend of 70% technical + 30% LLM, +5 for aligned catalysts

Most days this produces **0–3 signals**. No signal *is* a signal.

## Honest expectations

The 90% figure measures **how strongly the evidence agrees**, not a promised win rate.
Backtests of confluence systems like this typically show a **50–65% win rate** — which is
solidly profitable at 1:2 risk-reward (6 wins × 2R − 4 losses × 1R = +8R per 10 trades).
Verify it yourself on any symbol with the built-in backtester before trusting it.

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env        # add your OPENROUTER_API_KEY (free at openrouter.ai)
                            # and/or GROQ_API_KEY (free at console.groq.com)
```

## Usage

```bash
python main.py                          # full watchlist, news + LLM validation
python main.py --symbol HDFCBANK.NS    # single symbol
python main.py --no-llm --no-news      # fast technical-only mode
python scheduler.py                     # daemon: runs daily 08:45 IST, skips NSE holidays

# Verify historical performance of the exact same engine:
python -m backtest.backtest --symbol HDFCBANK.NS --period 2y
python -m backtest.backtest --symbol GC=F --period 2y --min-confluence 6
```

Outputs land in `reports/`: a JSON file per run plus `trades_history.csv` (the audit
trail for measuring live hit rate). Logs rotate daily in `logs/`.

## Configuration

Everything tunable lives in `config.py`: watchlist, confluence/confidence thresholds,
ATR multipliers, LLM model cascade, schedule time. Environment overrides:
`MIN_CONFLUENCE_SCORE`, `MIN_CONFIDENCE_PCT`, `LOG_LEVEL`.

## Notes

- Gold uses **GC=F** (COMEX futures) — 98%+ correlated with MCX Gold and far better free
  data quality; the fetcher falls back to MCX-native tickers when available.
- With no LLM key the bot runs TA-only: the missing LLM weight drags blended confidence
  below the gate for all but near-perfect (9/9) setups — deliberately conservative.
- **Not investment advice.** Markets carry risk; position-size accordingly.
