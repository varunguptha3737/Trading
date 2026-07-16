# Gold MCX + Indian Stock Market Signal Bot

Daily trade signals for **Gold (MCX/COMEX)** and **NSE stocks**, built on a
weighted 8-indicator confluence engine, news-catalyst detection, and free-LLM validation via
OpenRouter/Groq. **Signal-only** — no auto-execution; you place trades manually.

## How it decides

Every symbol runs through the same pipeline:

1. **Trend energy** — ADX < 15 means a dead market: skip. At ADX ≥ 20 the momentum
   scorers switch to trend-following reads (RSI 50–70, price riding the upper Bollinger
   band and a pinned stochastic count as *confirmation*, not exhaustion).
2. **Volatility feasibility** — ATR must be 0.3%–5% of price (tradeable, not chaotic).
3. **Weighted confluence** — 8 indicators cast fractional votes in [−1, +1]:
   EMA alignment (×2.0), MACD (×1.5), ADX direction (×1.5), volume/OBV (×1.25),
   RSI (×1.0), pivots (×1.0), Bollinger %B (×0.75), stochastic (×0.75). Correlated
   momentum oscillators deliberately weigh less than independent trend/volume evidence.
   The signed weighted agreement becomes the technical confidence (0–100).
4. **Nifty regime filter** — a stock signal that fights the index regime is
   *downgraded* (capped at MODERATE), not silenced.
5. **Structure-aware exits** — stop behind the 10-bar swing low/high (±0.25×ATR buffer,
   clamped to 1–2.5×ATR); target at the nearest meaningful structure (pivot R2/S2 or
   50-bar extreme) or 2R. Risk-reward must be ≥ 1:1.5.
6. **News check** — Google News + yfinance headlines, catalyst tags (ORDER_WIN,
   EARNINGS_BEAT, …), earnings-date event risk; conflicting news blocks the signal.
7. **LLM validation** — a free OpenRouter/Groq model reviews the full thesis and shifts
   confidence by at most ±15 points; an explicit REJECT kills the signal. With no LLM
   key the technical score stands unchanged (the old 70/30 blend silently capped
   every no-LLM run at 85%).

Signals are emitted in two honest tiers — **STRONG** (confidence ≥ 70) and
**MODERATE** (≥ 55) — plus a *near-miss table* showing what almost fired and why,
so a quiet day is explainable instead of a blank wall.

Every signal includes a **position-size suggestion**: quantity sized so a stop-out
loses `RISK_PER_TRADE_PCT`% (default 1%) of `CAPITAL`.

## Honest expectations

Confidence measures **how strongly the evidence agrees**, not a promised win rate.
Backtests of confluence systems like this typically show a **50–65% win rate** — profitable
at these risk-reward ratios, but never guaranteed. Verify it yourself on any symbol with
the built-in backtester before trusting it.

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
python -m backtest.backtest --all --period 2y            # whole watchlist + tier stats
python -m backtest.backtest --symbol GC=F --min-confidence 60

# Run the unit tests:
python -m pytest tests/ -q
```

Outputs land in `reports/`: a JSON file per run plus `trades_history.csv` (the audit
trail for measuring live hit rate; an old-schema file is set aside as
`trades_history_legacy.csv` automatically). Logs rotate daily in `logs/`.

The backtester prints a **rejection histogram** (which gate filtered how many bars)
and per-tier stats, so you can see quantitatively why the bot is quiet — and that
MODERATE signals still carry positive expectancy before acting on them.

## Configuration

Everything tunable lives in `config.py`: watchlist, tier thresholds, indicator weights,
ATR/stop clamps, LLM model cascade, schedule time. Environment overrides:
`MIN_CONFIDENCE_STRONG`, `MIN_CONFIDENCE_MODERATE`, `CAPITAL`, `RISK_PER_TRADE_PCT`,
`LOG_LEVEL`.

## Notes

- Gold uses **GC=F** (COMEX futures) — 98%+ correlated with MCX Gold and far better free
  data quality; the fetcher falls back to MCX-native tickers when available.
- The last candle is dropped when it is still forming (GC=F trades nearly 24h, so the
  08:45 IST pre-market run always sees a live gold bar) — indicators only ever read
  completed candles.
- With no LLM key the bot runs TA-only at full strength; the LLM adds/removes up to
  15 confidence points and can veto, but its absence no longer mutes the bot.
- **Not investment advice.** Markets carry risk; the position-size suggestion assumes
  the configured capital and risk tolerance are yours to lose.
