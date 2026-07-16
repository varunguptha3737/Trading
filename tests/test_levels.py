"""Pivot arithmetic, structure-aware exits, and position sizing."""

import numpy as np
import pytest

import config
from analysis import indicators, levels
from tests.conftest import make_ohlcv


def test_pivot_points_arithmetic():
    df = make_ohlcv([100.0, 102.0, 101.0])
    # pivots come from the *previous completed* candle (index -2)
    prev = df.iloc[-2]
    h, l, c = float(prev["High"]), float(prev["Low"]), float(prev["Close"])
    p = (h + l + c) / 3
    piv = levels.pivot_points(df)
    assert piv["pivot"] == pytest.approx(p)
    assert piv["r1"] == pytest.approx(2 * p - l)
    assert piv["s1"] == pytest.approx(2 * p - h)
    assert piv["r2"] == pytest.approx(p + (h - l))
    assert piv["s2"] == pytest.approx(p - (h - l))


def test_swing_levels_excludes_live_bar():
    closes = np.full(30, 100.0)
    closes[-1] = 80.0  # crash on the live bar must not move the swing low
    df = make_ohlcv(closes)
    swing_low, swing_high = levels.swing_levels(df, lookback=10)
    assert swing_low > 90


@pytest.mark.parametrize("direction", ["BUY", "SELL"])
def test_smart_levels_stop_within_atr_band(direction, trending_up_df):
    df_ind = indicators.enrich(trending_up_df)
    snap = indicators.snapshot(df_ind)
    piv = levels.pivot_points(df_ind)
    close, atr_val = snap["Close"], snap["atr"]
    entry, target, stop, rr = levels.smart_levels(direction, close, atr_val, df_ind, piv)
    dist = abs(entry - stop)
    assert config.ATR_STOP_MIN_MULT * atr_val <= dist <= config.ATR_STOP_MAX_MULT * atr_val + 1e-9
    assert rr >= config.MIN_RISK_REWARD
    if direction == "BUY":
        assert stop < entry < target
    else:
        assert target < entry < stop


def test_position_size_risks_configured_fraction():
    qty, risk_amount = levels.position_size(100.0, 95.0, capital=100_000, risk_pct=1.0)
    assert qty == 200  # 1000 rupees risk / 5 per share
    assert risk_amount == pytest.approx(1000.0)


def test_position_size_degenerate_stop():
    assert levels.position_size(100.0, 100.0) == (0, 0.0)
