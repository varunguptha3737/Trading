"""Support/resistance: classic pivot points from the previous completed candle
(never the live bar — avoids look-ahead bias) plus ATR-based entry/target/SL."""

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
    """Returns (entry, target, stop_loss, risk_reward). SL 1.5×ATR, target 3×ATR → 1:2."""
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
