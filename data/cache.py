"""Local CSV cache so repeated runs don't hammer yfinance."""

import os
import time

import pandas as pd

import config
from utils.logger import get_logger

log = get_logger("data.cache")


def _path(symbol: str, interval: str) -> str:
    safe = symbol.replace("=", "_").replace("^", "IDX_").replace("/", "_")
    return os.path.join(config.CACHE_DIR, f"{safe}_{interval}.csv")


def load(symbol: str, interval: str) -> pd.DataFrame | None:
    path = _path(symbol, interval)
    if not os.path.exists(path):
        return None
    age_hours = (time.time() - os.path.getmtime(path)) / 3600
    if age_hours > config.CACHE_MAX_AGE_HOURS:
        return None
    try:
        df = pd.read_csv(path, index_col=0, parse_dates=True)
        log.debug(f"cache hit {symbol} ({age_hours:.1f}h old)")
        return df
    except Exception as exc:
        log.warning(f"cache read failed for {symbol}: {exc}")
        return None


def save(symbol: str, interval: str, df: pd.DataFrame) -> None:
    try:
        os.makedirs(config.CACHE_DIR, exist_ok=True)
        df.to_csv(_path(symbol, interval))
    except Exception as exc:
        log.warning(f"cache write failed for {symbol}: {exc}")
