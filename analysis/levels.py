"""Support/resistance: classic pivot points from the previous completed candle
(never the live bar — avoids look-ahead bias), structure-aware entry/target/SL,
and position sizing."""

import math

import pandas as pd

import config


def pivot_points(df: pd.DataFrame) -> dict:
    prev = df.iloc[-2]  # previous *completed* candle
    h, l, c = float(prev["High"]), float(prev["Low"]), float(prev["Close"])
    p = (h + l + c) / 3
    return {
        "pivot": p,
        "r1": 2 * p - l, "r2": p + (h - l), "r3": h + 2 * (p - l),
        "s1": 2 * p - h, "s2": p - (h - l), "s3": l - 2 * (h - p),
    }


def key_levels(df: pd.DataFrame, lookback: int = 50) -> dict:
    window = df.iloc[-lookback:]
    return {"recent_high": float(window["High"].max()), "recent_low": float(window["Low"].min())}


def entry_target_sl(direction: str, close: float, atr_val: float) -> tuple[float, float, float, float]:
    """Returns (entry, target, stop_loss, risk_reward). SL 1.5×ATR, target 3×ATR → 1:2.
    Pure-ATR fallback — smart_levels() is preferred when a DataFrame is available."""
    if direction == "BUY":
        entry = close * 1.001  # small buffer above market for a limit order
        stop = entry - config.ATR_MULTIPLIER_SL * atr_val
        target = entry + config.ATR_MULTIPLIER_TARGET * atr_val
    else:
        entry = close * 0.999
        stop = entry + config.ATR_MULTIPLIER_SL * atr_val
        target = entry - config.ATR_MULTIPLIER_TARGET * atr_val
    risk = abs(entry - stop)
    rr = abs(target - entry) / risk if risk > 0 else 0.0
    return entry, target, stop, rr


def swing_levels(df: pd.DataFrame, lookback: int | None = None) -> tuple[float, float]:
    """(swing_low, swing_high) of the last `lookback` completed candles,
    excluding the latest bar so the stop sits behind established structure."""
    lookback = lookback or config.SWING_LOOKBACK
    window = df.iloc[-(lookback + 1):-1] if len(df) > lookback else df.iloc[:-1]
    return float(window["Low"].min()), float(window["High"].max())


def smart_levels(
    direction: str, close: float, atr_val: float, df: pd.DataFrame, piv: dict
) -> tuple[float, float, float, float]:
    """Structure-aware (entry, target, stop_loss, risk_reward).

    Stop: behind the recent swing low/high ± an ATR buffer, clamped to
    [ATR_STOP_MIN_MULT, ATR_STOP_MAX_MULT]×ATR from entry so it is neither
    inside the noise nor uselessly far.
    Target: the nearest meaningful structure (pivot R2/S2 or the 50-bar
    extreme) that still offers MIN_RISK_REWARD; otherwise a plain 2R.
    """
    swing_low, swing_high = swing_levels(df)
    if math.isnan(swing_low) or math.isnan(swing_high):
        return entry_target_sl(direction, close, atr_val)
    kl = key_levels(df)

    if direction == "BUY":
        entry = close * 1.001
        raw_stop = swing_low - config.ATR_STOP_BUFFER * atr_val
        stop = min(max(raw_stop, entry - config.ATR_STOP_MAX_MULT * atr_val),
                   entry - config.ATR_STOP_MIN_MULT * atr_val)
        risk = entry - stop
        floor = entry + config.MIN_RISK_REWARD * risk
        structure = [x for x in (piv.get("r2"), kl.get("recent_high")) if x and x >= floor]
        target = min(structure) if structure else entry + 2.0 * risk
    else:
        entry = close * 0.999
        raw_stop = swing_high + config.ATR_STOP_BUFFER * atr_val
        stop = max(min(raw_stop, entry + config.ATR_STOP_MAX_MULT * atr_val),
                   entry + config.ATR_STOP_MIN_MULT * atr_val)
        risk = stop - entry
        floor = entry - config.MIN_RISK_REWARD * risk
        structure = [x for x in (piv.get("s2"), kl.get("recent_low")) if x and 0 < x <= floor]
        target = max(structure) if structure else entry - 2.0 * risk

    rr = abs(target - entry) / risk if risk > 0 else 0.0
    return entry, target, stop, rr


def position_size(entry: float, stop: float,
                  capital: float | None = None, risk_pct: float | None = None) -> tuple[int, float]:
    """(quantity, risk_amount): shares/units such that a stop-out loses at most
    capital × risk_pct%. Suggestion only — the bot never places orders."""
    capital = config.CAPITAL if capital is None else capital
    risk_pct = config.RISK_PER_TRADE_PCT if risk_pct is None else risk_pct
    per_unit = abs(entry - stop)
    if per_unit <= 0 or entry <= 0:
        return 0, 0.0
    qty = int(capital * risk_pct / 100.0 / per_unit)
    return qty, round(qty * per_unit, 2)
