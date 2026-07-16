"""The confluence engine: 8 directional indicator scorers each cast a weighted
fractional vote in [-1, +1] (ATR acts as a volatility feasibility gate, not a
vote). Momentum oscillators are regime-aware: in a trending market (ADX >=
ADX_TREND_THRESHOLD) RSI 50-70, %B riding the upper band and a rising
stochastic are read as trend *confirmation* rather than exhaustion. The
weighted agreement score becomes the technical confidence; signals are tiered
STRONG / MODERATE instead of pass/fail."""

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
    confluence_score: int     # indicators voting with the signal (0-8)
    bullish_votes: int
    bearish_votes: int
    technical_confidence: float
    final_confidence: float
    current_price: float
    entry_price: float
    target_price: float
    stop_loss: float
    risk_reward: float
    timeframe: str            # swing | positional
    holding_days: str         # expected holding period, e.g. "2-5 trading days"
    indicator_details: dict
    pivots: dict
    weighted_score: float = 0.0       # signed weighted agreement in [-1, +1]
    strength: str | None = None       # STRONG | MODERATE (set at emission)
    regime_conflict: bool = False     # signal fights the Nifty regime → capped at MODERATE
    position_size: int | None = None
    risk_amount: float | None = None
    llm_verdict: str | None = None
    llm_confidence: float | None = None
    llm_reasoning: str | None = None
    macro_risks: list = field(default_factory=list)
    news_sentiment: float | None = None
    news_catalysts: list = field(default_factory=list)
    event_risk: str | None = None
    timestamp: str | None = None


@dataclass
class Rejection:
    """Why a symbol produced no signal — powers the near-miss table and the
    backtester's rejection histogram."""
    symbol: str
    gate: str                 # data | trend | volatility | confluence | risk_reward
    detail: str
    direction: str | None = None
    tech_confidence: float | None = None


# ── the scorers: each returns (vote in [-1, +1], human-readable detail) ──────

def _score_rsi(s: dict, trending: bool):
    r = s.get("rsi")
    if r is None:
        return 0, "RSI: n/a"
    if trending:
        if r >= 80:
            return -0.5, f"RSI({r:.1f}) extremely extended — pullback risk"
        if r >= 70:
            return 0.25, f"RSI({r:.1f}) strong but stretched"
        if r >= 50:
            return 1, f"RSI({r:.1f}) momentum confirmation (trend regime)"
        if r >= 40:
            return -0.5, f"RSI({r:.1f}) momentum fading"
        return -1, f"RSI({r:.1f}) momentum broken — bearish"
    # ranging market: classic mean-reversion reads
    if r < 35:
        return 1, f"RSI({r:.1f}) oversold — bounce expected"
    if r < 50:
        return 0.5, f"RSI({r:.1f}) recovering from lows"
    if r < 65:
        return -0.5, f"RSI({r:.1f}) fading from highs"
    return -1, f"RSI({r:.1f}) overbought — correction risk"


def _score_macd(s: dict):
    m, sig, h, ph = s.get("macd"), s.get("signal"), s.get("hist"), s.get("prev_hist")
    if m is None or sig is None:
        return 0, "MACD: n/a"
    if m > sig:
        strong = h is not None and ph is not None and h > 0 and h > ph
        return 1, f"MACD bullish{', histogram expanding' if strong else ''} ({m - sig:+.3f})"
    strong = h is not None and ph is not None and h < 0 and h < ph
    return -1, f"MACD bearish{', histogram expanding' if strong else ''} ({m - sig:+.3f})"


def _score_bollinger(s: dict, trending: bool):
    b = s.get("bb_pctb")
    if b is None:
        return 0, "Bollinger: n/a"
    if trending:
        if b > 1.05:
            return 0, f"Price beyond upper band (%B={b:.2f}) — overextended, no vote"
        if b > 0.60:
            return 1, f"Riding the upper band (%B={b:.2f}) — trend strength"
        if b < -0.05:
            return 0, f"Price beyond lower band (%B={b:.2f}) — overextended, no vote"
        if b < 0.40:
            return -1, f"Walking the lower band (%B={b:.2f}) — bearish pressure"
        return 0, f"Bollinger neutral (%B={b:.2f})"
    # ranging market: fade the bands
    if b < 0.10:
        return 1, f"Price at/below lower band (%B={b:.2f}) — strong bounce setup"
    if b < 0.40:
        return 0.5, f"Price in lower Bollinger zone (%B={b:.2f})"
    if b > 0.90:
        return -1, f"Price at/above upper band (%B={b:.2f}) — rejection likely"
    if b > 0.60:
        return -0.5, f"Price in upper Bollinger zone (%B={b:.2f})"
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
        return 0.5, "OBV rising — accumulation"
    if obv_now < obv_prev:
        return -0.5, "OBV falling — distribution"
    return 0, "Volume neutral"


def _score_adx(s: dict):
    a, pdi, mdi = s.get("adx"), s.get("plus_di"), s.get("minus_di")
    if a is None:
        return 0, "ADX: n/a"
    if a < config.ADX_TREND_THRESHOLD:
        return 0, f"ADX({a:.1f}) below {config.ADX_TREND_THRESHOLD:.0f} — no established trend"
    if pdi is not None and mdi is not None and pdi > mdi:
        return 1, f"ADX({a:.1f}) strong trend, DI+({pdi:.1f}) > DI-({mdi:.1f})"
    return -1, f"ADX({a:.1f}) strong trend, DI-({mdi:.1f}) > DI+({pdi:.1f})"


def _atr_feasible(s: dict) -> tuple[bool, str]:
    """Volatility feasibility gate — NOT a directional vote (a non-directional
    +1 here used to bias every borderline setup toward BUY)."""
    a, close = s.get("atr"), s.get("Close")
    if a is None or close is None or close == 0:
        return False, "ATR: n/a"
    pct = a / close * 100
    if config.ATR_MIN_PCT <= pct <= config.ATR_MAX_PCT:
        return True, f"ATR({a:.2f}, {pct:.1f}% of price) — tradeable volatility"
    return False, f"ATR {pct:.1f}% of price — outside tradeable band"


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
        return 0.5, f"Above daily pivot ({piv['pivot']:.2f}) — bullish bias"
    return -0.5, f"Below daily pivot ({piv['pivot']:.2f}) — bearish bias"


def _score_stochastic(s: dict, trending: bool):
    k, d = s.get("stoch_k"), s.get("stoch_d")
    if k is None or d is None:
        return 0, "Stochastic: n/a"
    if trending:
        # in a trend, overbought/oversold persists — read the cross instead
        if k > 80 and d > 80:
            return (0.5, f"Stochastic pinned high (K={k:.1f}) — trend intact") if k > d \
                else (0, f"Stochastic high but rolling over (K={k:.1f})")
        if k < 20 and d < 20:
            return (-0.5, f"Stochastic pinned low (K={k:.1f}) — downtrend intact") if k < d \
                else (0, f"Stochastic low but curling up (K={k:.1f})")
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
    if adx_value is not None and adx_value >= 30:
        return "swing"       # strong trend: expect the move to play out in days
    return "positional"      # steadier trend: give it weeks


def assign_strength(sig: Signal) -> str | None:
    """Tier from final confidence. Regime-conflicting signals can never be
    STRONG — they fight the index and deserve extra caution, not silence."""
    fc = sig.final_confidence
    if fc >= config.MIN_CONFIDENCE_STRONG and not sig.regime_conflict:
        return "STRONG"
    if fc >= config.MIN_CONFIDENCE_MODERATE:
        return "MODERATE"
    return None


def generate(symbol: str, df: pd.DataFrame, regime: str = "NEUTRAL") -> Signal | None:
    sig, _ = generate_ex(symbol, df, regime)
    return sig


def generate_ex(symbol: str, df: pd.DataFrame, regime: str = "NEUTRAL") -> tuple[Signal | None, Rejection | None]:
    """Run the full confluence pipeline for one symbol.
    Returns (signal, None) or (None, rejection) explaining which gate failed."""
    df_ind = indicators.enrich(df)
    snap = indicators.snapshot(df_ind)
    piv = levels.pivot_points(df_ind)

    # Gate 1: minimum trend energy — dead-flat markets are untradeable
    adx_val = snap.get("adx")
    if adx_val is None or adx_val < config.ADX_MIN_TRADEABLE:
        detail = f"ADX={adx_val:.1f} < {config.ADX_MIN_TRADEABLE:.0f} — dead market" \
            if adx_val is not None else "ADX unavailable"
        log.debug(f"{symbol}: skipped — {detail}")
        return None, Rejection(symbol, "trend", detail)

    # Gate 2: volatility feasibility (replaces the old always-bullish ATR vote)
    atr_ok, atr_msg = _atr_feasible(snap)
    if not atr_ok:
        log.debug(f"{symbol}: skipped — {atr_msg}")
        return None, Rejection(symbol, "volatility", atr_msg)

    trending = adx_val >= config.ADX_TREND_THRESHOLD
    scorers = {
        "RSI": _score_rsi(snap, trending),
        "MACD": _score_macd(snap),
        "BOLLINGER": _score_bollinger(snap, trending),
        "EMA_TREND": _score_ema_trend(snap),
        "VOLUME": _score_volume(snap),
        "ADX": _score_adx(snap),
        "PIVOTS": _score_pivots(snap, piv),
        "STOCHASTIC": _score_stochastic(snap, trending),
    }
    details = {name: f"[{'+' if v > 0 else '-' if v < 0 else '0'}] {msg}" for name, (v, msg) in scorers.items()}
    details["ATR"] = f"[✓] {atr_msg}"
    details["REGIME_READ"] = f"[i] scored as {'TRENDING' if trending else 'RANGING'} market (ADX={adx_val:.1f})"

    total_weight = sum(config.INDICATOR_WEIGHTS[name] for name in scorers)
    weighted = sum(config.INDICATOR_WEIGHTS[name] * v for name, (v, _) in scorers.items()) / total_weight
    bullish = sum(1 for v, _ in scorers.values() if v > 0.25)
    bearish = sum(1 for v, _ in scorers.values() if v < -0.25)

    direction = "BUY" if weighted > 0 else "SELL"
    tech_conf = round(abs(weighted) * 100, 1)

    # Gate 3: weighted agreement must clear at least the MODERATE bar
    if tech_conf < config.MIN_CONFIDENCE_MODERATE:
        detail = f"weighted agreement {tech_conf:.0f}% < {config.MIN_CONFIDENCE_MODERATE:.0f}% ({bullish}B/{bearish}S)"
        log.debug(f"{symbol}: {detail}")
        return None, Rejection(symbol, "confluence", detail, direction, tech_conf)

    # Gate 4: market regime — fighting the index downgrades, no longer vetoes
    is_stock = symbol.endswith((".NS", ".BO"))
    regime_conflict = is_stock and (
        (regime == "BEARISH" and direction == "BUY") or (regime == "BULLISH" and direction == "SELL")
    )
    if regime_conflict:
        details["REGIME"] = f"[!] {direction} against {regime} Nifty regime — capped at MODERATE"
        log.info(f"{symbol}: {direction} fights the {regime} regime — downgraded, not vetoed")

    # Gate 5: risk-reward on structure-aware levels
    close, atr_val = snap["Close"], snap.get("atr")
    entry, target, stop, rr = levels.smart_levels(direction, close, atr_val, df_ind, piv)
    if rr < config.MIN_RISK_REWARD:
        detail = f"R:R {rr:.2f} below {config.MIN_RISK_REWARD}"
        log.debug(f"{symbol}: {detail}")
        return None, Rejection(symbol, "risk_reward", detail, direction, tech_conf)

    qty, risk_amount = levels.position_size(entry, stop)
    timeframe = _timeframe(adx_val)

    return Signal(
        symbol=symbol,
        exchange=config.exchange_for(symbol),
        direction=direction,
        confluence_score=max(bullish, bearish),
        bullish_votes=bullish,
        bearish_votes=bearish,
        technical_confidence=tech_conf,
        final_confidence=tech_conf,  # updated after LLM validation
        current_price=round(close, 2),
        entry_price=round(entry, 2),
        target_price=round(target, 2),
        stop_loss=round(stop, 2),
        risk_reward=round(rr, 2),
        timeframe=timeframe,
        holding_days=config.TIMEFRAME_HOLDING.get(timeframe, "2-5 trading days"),
        indicator_details=details,
        pivots={k: round(v, 2) for k, v in piv.items()},
        weighted_score=round(weighted, 3),
        regime_conflict=regime_conflict,
        position_size=qty,
        risk_amount=risk_amount,
    ), None
