"""Deterministic synthetic OHLCV fixtures for the indicator / signal tests."""

import os
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

N_BARS = 300


def make_ohlcv(closes, volumes=None) -> pd.DataFrame:
    closes = np.asarray(closes, dtype=float)
    n = len(closes)
    opens = np.concatenate([[closes[0]], closes[:-1]])
    highs = np.maximum(opens, closes) * 1.004
    lows = np.minimum(opens, closes) * 0.996
    if volumes is None:
        volumes = np.full(n, 1_000_000.0)
    idx = pd.bdate_range("2022-01-03", periods=n)
    return pd.DataFrame(
        {"Open": opens, "High": highs, "Low": lows, "Close": closes, "Volume": volumes},
        index=idx,
    )


# seed 24 yields a realistic trend in both directions: momentum in the
# confirmation zone (not saturated) and a final bar that continues the move
_TREND_SEED = 24


@pytest.fixture
def trending_up_df() -> pd.DataFrame:
    rng = np.random.default_rng(_TREND_SEED)
    steps = rng.normal(0.003, 0.01, N_BARS)
    closes = 100 * np.exp(np.cumsum(steps))
    volumes = np.linspace(1_000_000, 1_500_000, N_BARS)
    return make_ohlcv(closes, volumes)


@pytest.fixture
def trending_down_df() -> pd.DataFrame:
    rng = np.random.default_rng(_TREND_SEED)
    steps = rng.normal(-0.003, 0.01, N_BARS)
    closes = 100 * np.exp(np.cumsum(steps))
    volumes = np.linspace(1_000_000, 1_500_000, N_BARS)
    return make_ohlcv(closes, volumes)


@pytest.fixture
def ranging_df() -> pd.DataFrame:
    rng = np.random.default_rng(7)
    t = np.arange(N_BARS)
    closes = 100 + 1.5 * np.sin(t / 6.0) + rng.normal(0, 0.15, N_BARS)
    return make_ohlcv(closes)
