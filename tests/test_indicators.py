"""Sanity checks on the hand-rolled indicator math."""

import numpy as np
import pandas as pd

from analysis import indicators
from tests.conftest import make_ohlcv


def test_rsi_bounds(trending_up_df):
    r = indicators.rsi(trending_up_df["Close"]).dropna()
    assert ((r >= 0) & (r <= 100)).all()


def test_rsi_pure_uptrend_saturates():
    closes = pd.Series(np.arange(1, 101, dtype=float))
    assert indicators.rsi(closes).iloc[-1] > 95


def test_rsi_flat_is_neutral():
    closes = pd.Series(np.full(100, 50.0))
    assert indicators.rsi(closes).iloc[-1] == 50.0


def test_atr_positive(trending_up_df):
    a = indicators.atr(trending_up_df).dropna()
    assert (a > 0).all()


def test_adx_bounds(trending_up_df):
    out = indicators.adx(trending_up_df).dropna()
    assert ((out["adx"] >= 0) & (out["adx"] <= 100)).all()


def test_adx_higher_in_trend(trending_up_df, ranging_df):
    trend_adx = indicators.adx(trending_up_df)["adx"].iloc[-1]
    range_adx = indicators.adx(ranging_df)["adx"].iloc[-1]
    assert trend_adx > range_adx


def test_macd_sign_matches_trend(trending_up_df, trending_down_df):
    up = indicators.macd(trending_up_df["Close"]).iloc[-1]
    down = indicators.macd(trending_down_df["Close"]).iloc[-1]
    assert up["macd"] > 0
    assert down["macd"] < 0


def test_stochastic_bounds(trending_up_df):
    out = indicators.stochastic(trending_up_df).dropna()
    assert ((out["stoch_k"] >= 0) & (out["stoch_k"] <= 100)).all()


def test_snapshot_returns_floats_or_none(trending_up_df):
    snap = indicators.snapshot(indicators.enrich(trending_up_df))
    for key, val in snap.items():
        assert val is None or isinstance(val, float), key
    assert snap["Close"] is not None
    assert snap["adx"] is not None


def test_snapshot_handles_nan_head():
    df = make_ohlcv(np.linspace(100, 120, 30))  # too short for EMA-200 → NaNs
    snap = indicators.snapshot(indicators.enrich(df))
    assert snap["ema200"] is None or isinstance(snap["ema200"], float)
