"""The confluence engine: 9 independent indicator scorers vote +1 (bullish),
-1 (bearish) or 0 (neutral). A signal is emitted only when at least
MIN_CONFLUENCE_SCORE votes agree in one direction, ADX confirms a real trend,
and the ATR-derived trade offers >= 1:2 risk-reward."""

from dataclasses import dataclass, field

import pandas as pd

import config
from analysis import indicators, levels
from utils.logger import get_logger

log = get_logger("analysis.signals")


@dataclass
class Signal:
    symbol: str
    exchange: str
    direction: str            # BUY | SELL
    confluence_score: int     # votes in winning direction (0-9)
    bullish_votes: int
    bearish_votes: int
    technical_confidence: float
    final_confidence: float
    current_price: float
    entry_price: float
    target_price: float
    stop_loss: float
    risk_reward: float
    timeframe: str            # intraday | swing | positional
    holding_days: str         # expected holding period, e.g. "2-5 trading days"
    indicator_details: dict
    pivots: dict
    llm_verdict: str | None = None
    llm_confidence: float | None = None
    llm_reasoning: str | None = None
    macro_risks: list = field(default_factory=list)
    news_sentiment: float | None = None
    news_catalysts: list = field(default_factory=list)
    event_risk: str | None = None
    timestamp: str | None = None


# ── the 9 scorers: each returns (vote, human-readable detail) ─────────────

def _score_rsi(s: dict):
    r = s.get("rsi")
    if r is None:
        return 0, "RSI: n/a"
    if r < 35:
        return 1, f"RSI({r:.1f}) oversold — bounce expected"
    if r < 50:
        return 1, f"RSI({r:.1f}) bullish accumulation zone"
    if r < 65:
        return -1, f"RSI({r:.1f}) bearish distribution zone"
    return -1, f"RSI({r:.1f}) overbought — correction risk"


def _score_macd(s: dict):
    m, sig, h, ph = s.get("macd"), s.get("signal"), s.get("hist"), s.get("prev_hist")
    if m is None or sig is None:
        return 0, "MACD: n/a"
    if m > sig:
        strong = h is not None and ph is not None and h > 0 and h > ph
        return 1, f"MACD bullish{' , histogram expanding' if strong else ''} ({m - sig:+.3f})"
    strong = h is not None and ph is not None and h < 0 and h < ph
    return -1, f"MACD bearish{', histogram expanding' if strong else ''} ({m - sig:+.3f})"


def _score_bollinger(s: dict):
    b = s.get("bb_pctb")
    if b is None:
        return 0, "Bollinger: n/a"
    if b < 0.10:
        return 1, f"Price at/below lower band (%B={b:.2f}) — strong bounce setup"
    if b < 0.40:
        return 1, f"Price in lower Bollinger zone (%B={b:.2f})"
    if b > 0.90:
        return -1, f"Price at/above upper band (%B={b:.2f}) — rejection likely"
    if b > 0.60:
        return -1, f"Price in upper Bollinger zone (%B={b:.2f})"
    return 0, f"Bollinger neutral (%B={b:.2f})"


def _score_ema_trend(s: dict):
    close, e20, e50, e200 = s.get("Close"), s.get("ema20"), s.get("ema50"), s.get("ema200")
    if close is None or e20 is None or e50 is None:
        return 0, "EMA trend: n/a"
    checks = [close > e20, close > e50, e20 > e50]
    if e200 is not None:
        checks.append(close > e200)
    bullish = sum(checks)
    total = len(checks)
    if bullish >= total - 1:
        return 1, f"EMA bullish alignment ({bullish}/{total} checks)"
    if bullish <= 1:
        return -1, f"EMA bearish alignment / death-cross config ({bullish}/{total})"
    return 0, f"EMA mixed ({bullish}/{total})"


def _score_volume(s: dict):
    vr, obv_now, obv_prev = s.get("vol_ratio"), s.get("obv"), s.get("prev_obv")
    close, prev_close = s.get("Close"), s.get("prev_Close")
    if vr is None or obv_now is None or obv_prev is None:
        return 0, "Volume: n/a"
    bullish_candle = close is not None and prev_close is not None and close > prev_close
    if vr > 1.5:
        if bullish_candle and obv_now > obv_prev:
            return 1, f"Volume surge ({vr:.1f}x avg) confirms bullish move, OBV rising"
        if not bullish_candle:
            return -1, f"Volume surge ({vr:.1f}x avg) confirms bearish move"
    if obv_now > obv_prev:
        return 1, "OBV rising — accumulation"
    if obv_now < obv_prev:
        return -1, "OBV falling — distribution"
    return 0, "Volume neutral"


def _score_adx(s: dict):
    a, pdi, mdi = s.get("adx"), s.get("plus_di"), s.get("minus_di")
    if a is None:
        return 0, "ADX: n/a"
    if a < config.ADX_TREND_THRESHOLD:
        return 0, f"ADX({a:.1f}) below {config.ADX_TREND_THRESHOLD:.0f} — ranging market, NO TRADE"
    if pdi is not None and mdi is not None and pdi > mdi:
        return 1, f"ADX({a:.1f}) strong trend, DI+({pdi:.1f}) > DI-({mdi:.1f})"
    return -1, f"ADX({a:.1f}) strong trend, DI-({mdi:.1f}) > DI+({pdi:.1f})"


def _score_atr(s: dict):
    """Feasibility gate, not directional: votes with the majority only when
    volatility is in a tradeable band (0.3%–5% of price)."""
    a, close = s.get("atr"), s.get("Close")
    if a is None or close is None or close == 0:
        return 0, "ATR: n/a"
    pct = a / close * 100
    if 0.3 <= pct <= 5.0:
        return 1, f"ATR({a:.2f}, {pct:.1f}% of price) — tradeable volatility"
    return 0, f"ATR {pct:.1f}% of price — outside tradeable band"


def _score_pivots(s: dict, piv: dict):
    close = s.get("Close")
    if close is None:
        return 0, "Pivots: n/a"
    for lvl in ("s1", "s2"):
        if abs(close - piv[lvl]) / close < 0.015 and close > piv[lvl]:
            return 1, f"Bouncing off support {lvl.upper()} ({piv[lvl]:.2f})"
    for lvl in ("r1", "r2"):
        if abs(close - piv[lvl]) / close < 0.015:
            return -1, f"At resistance {lvl.upper()} ({piv[lvl]:.2f}) — rejection risk"
    if close > piv["pivot"]:
        return 1, f"Above daily pivot ({piv['pivot']:.2f}) — bullish bias"
    return -1, f"Below daily pivot ({piv['pivot']:.2f}) — bearish bias"


def _score_stochastic(s: dict):
    k, d = s.get("stoch_k"), s.get("stoch_d")
    if k is None or d is None:
        return 0, "Stochastic: n/a"
    if k < 20 and d < 20:
        return 1, f"Stochastic deeply oversold (K={k:.1f}, D={d:.1f})"
    if k > 80 and d > 80:
        return -1, f"Stochastic deeply overbought (K={k:.1f}, D={d:.1f})"
    if k > d and k > 50:
        return 1, f"Stochastic bullish cross above midline (K={k:.1f})"
    if k < d and k < 50:
        return -1, f"Stochastic bearish cross below midline (K={k:.1f})"
    return 0, f"Stochastic neutral (K={k:.1f})"


def _timeframe(adx_value: float | None) -> str:
    if adx_value is None:
        return "swing"
    if adx_value > 40:
        return "swing"       # very strong trend: 3-10 day move
    if adx_value >= config.ADX_TREND_THRESHOLD:
        return "positional"  # steady trend: hold longer
    return "intraday"


def generate(symbol: str, df: pd.DataFrame, regime: str = "NEUTRAL") -> Signal | None:
    """Run the full confluence pipeline for one symbol. Returns None (= HOLD /
    no signal) unless every gate passes."""
    df_ind = indicators.enrich(df)
    snap = indicators.snapshot(df_ind)
    piv = levels.pivot_points(df_ind)

    scorers = {
        "RSI": _score_rsi(snap),
        "MACD": _score_macd(snap),
        "BOLLINGER": _score_bollinger(snap),
        "EMA_TREND": _score_ema_trend(snap),
        "VOLUME": _score_volume(snap),
        "ADX": _score_adx(snap),
        "ATR": _score_atr(snap),
        "PIVOTS": _score_pivots(snap, piv),
        "STOCHASTIC": _score_stochastic(snap),
    }
    details = {name: f"[{'+' if v > 0 else '-' if v < 0 else '0'}] {msg}" for name, (v, msg) in scorers.items()}
    votes = [v for v, _ in scorers.values()]
    bullish = sum(1 for v in votes if v > 0)
    bearish = sum(1 for v in votes if v < 0)

    # Gate 1: ADX must confirm a trending market
    adx_val = snap.get("adx")
    if adx_val is None or adx_val < config.ADX_TREND_THRESHOLD:
        log.debug(f"{symbol}: skipped — ranging market (ADX={adx_val})")
        return None

    # Gate 2: confluence threshold
    direction = "BUY" if bullish > bearish else "SELL"
    score = max(bullish, bearish)
    if score < config.MIN_CONFLUENCE_SCORE:
        log.debug(f"{symbol}: confluence {score}/9 below threshold ({bullish}B/{bearish}S)")
        return None

    # Gate 3: market regime — don't fight the index (gold is exempt)
    is_stock = symbol.endswith((".NS", ".BO"))
    if is_stock and regime == "BEARISH" and direction == "BUY":
        log.info(f"{symbol}: BUY vetoed — Nifty regime is BEARISH")
        return None
    if is_stock and regime == "BULLISH" and direction == "SELL":
        log.info(f"{symbol}: SELL vetoed — Nifty regime is BULLISH")
        return None

    # Gate 4: risk-reward
    close, atr_val = snap["Close"], snap.get("atr")
    if not atr_val:
        return None
    entry, target, stop, rr = levels.entry_target_sl(direction, close, atr_val)
    if rr < config.MIN_RISK_REWARD:
        log.debug(f"{symbol}: R:R {rr:.2f} below {config.MIN_RISK_REWARD}")
        return None

    # Technical confidence: base from confluence + bonuses for exceptional strength
    base = score / 9 * 100
    bonus = (5.0 if adx_val > 40 else 0.0) + (5.0 if (snap.get("vol_ratio") or 0) > 2.0 else 0.0)
    tech_conf = min(100.0, base + bonus)
    timeframe = _timeframe(adx_val)

    return Signal(
        symbol=symbol,
        exchange=config.exchange_for(symbol),
        direction=direction,
        confluence_score=score,
        bullish_votes=bullish,
        bearish_votes=bearish,
        technical_confidence=round(tech_conf, 1),
        final_confidence=round(tech_conf, 1),  # updated after LLM validation
        current_price=round(close, 2),
        entry_price=round(entry, 2),
        target_price=round(target, 2),
        stop_loss=round(stop, 2),
        risk_reward=round(rr, 2),
        timeframe=timeframe,
        holding_days=config.TIMEFRAME_HOLDING.get(timeframe, "2-5 trading days"),
        indicator_details=details,
        pivots={k: round(v, 2) for k, v in piv.items()},
    )
