"""Technical indicators in pure pandas/numpy (no pandas-ta — it is broken on
numpy>=2). Formulas follow Wilder / standard definitions."""

import numpy as np
import pandas as pd


def rsi(close: pd.Series, length: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / length, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / length, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    out = 100 - (100 / (1 + rs))
    # zero average loss → pure uptrend (RSI 100); zero gain too → flat (50)
    return out.where(loss != 0, np.where(gain > 0, 100.0, 50.0))


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    ema_fast = close.ewm(span=fast, adjust=False).mean()
    ema_slow = close.ewm(span=slow, adjust=False).mean()
    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=signal, adjust=False).mean()
    return pd.DataFrame({"macd": macd_line, "signal": signal_line, "hist": macd_line - signal_line})


def bollinger(close: pd.Series, length: int = 20, std: float = 2.0) -> pd.DataFrame:
    mid = close.rolling(length).mean()
    dev = close.rolling(length).std(ddof=0)
    upper, lower = mid + std * dev, mid - std * dev
    width = (upper - lower).replace(0, np.nan)
    pctb = (close - lower) / width
    return pd.DataFrame({"bb_lower": lower, "bb_mid": mid, "bb_upper": upper, "bb_pctb": pctb})


def ema(close: pd.Series, length: int) -> pd.Series:
    return close.ewm(span=length, adjust=False).mean()


def true_range(df: pd.DataFrame) -> pd.Series:
    prev_close = df["Close"].shift(1)
    return pd.concat(
        [df["High"] - df["Low"], (df["High"] - prev_close).abs(), (df["Low"] - prev_close).abs()], axis=1
    ).max(axis=1)


def atr(df: pd.DataFrame, length: int = 14) -> pd.Series:
    return true_range(df).ewm(alpha=1 / length, adjust=False).mean()


def adx(df: pd.DataFrame, length: int = 14) -> pd.DataFrame:
    up = df["High"].diff()
    down = -df["Low"].diff()
    plus_dm = pd.Series(np.where((up > down) & (up > 0), up, 0.0), index=df.index)
    minus_dm = pd.Series(np.where((down > up) & (down > 0), down, 0.0), index=df.index)
    tr_smooth = true_range(df).ewm(alpha=1 / length, adjust=False).mean().replace(0, np.nan)
    plus_di = 100 * plus_dm.ewm(alpha=1 / length, adjust=False).mean() / tr_smooth
    minus_di = 100 * minus_dm.ewm(alpha=1 / length, adjust=False).mean() / tr_smooth
    di_sum = (plus_di + minus_di).replace(0, np.nan)
    dx = 100 * (plus_di - minus_di).abs() / di_sum
    return pd.DataFrame({"adx": dx.ewm(alpha=1 / length, adjust=False).mean(), "plus_di": plus_di, "minus_di": minus_di})


def stochastic(df: pd.DataFrame, k: int = 14, d: int = 3, smooth: int = 3) -> pd.DataFrame:
    low_min = df["Low"].rolling(k).min()
    high_max = df["High"].rolling(k).max()
    rng = (high_max - low_min).replace(0, np.nan)
    raw_k = 100 * (df["Close"] - low_min) / rng
    k_line = raw_k.rolling(smooth).mean()
    return pd.DataFrame({"stoch_k": k_line, "stoch_d": k_line.rolling(d).mean()})


def obv(df: pd.DataFrame) -> pd.Series:
    direction = np.sign(df["Close"].diff()).fillna(0)
    return (direction * df["Volume"]).cumsum()


def enrich(df: pd.DataFrame) -> pd.DataFrame:
    """Return OHLCV DataFrame with all indicator columns appended."""
    out = df.copy()
    out["rsi"] = rsi(out["Close"])
    out = out.join(macd(out["Close"]))
    out = out.join(bollinger(out["Close"]))
    out["ema20"] = ema(out["Close"], 20)
    out["ema50"] = ema(out["Close"], 50)
    out["ema200"] = ema(out["Close"], 200)
    out["atr"] = atr(out)
    out = out.join(adx(out))
    out = out.join(stochastic(out))
    out["obv"] = obv(out)
    out["vol_sma20"] = out["Volume"].rolling(20).mean()
    out["vol_ratio"] = out["Volume"] / out["vol_sma20"].replace(0, np.nan)
    return out


def snapshot(df_ind: pd.DataFrame) -> dict:
    """Latest + previous row as a flat dict for the scorer and LLM prompt."""
    cur, prev = df_ind.iloc[-1], df_ind.iloc[-2]

    def g(row, key):
        val = row.get(key)
        return None if val is None or (isinstance(val, float) and np.isnan(val)) else float(val)

    keys = [
        "Close", "Open", "High", "Low", "Volume", "rsi", "macd", "signal", "hist",
        "bb_pctb", "bb_lower", "bb_upper", "ema20", "ema50", "ema200", "atr",
        "adx", "plus_di", "minus_di", "stoch_k", "stoch_d", "obv", "vol_ratio",
    ]
    snap = {k: g(cur, k) for k in keys}
    snap.update({f"prev_{k}": g(prev, k) for k in ["Close", "hist", "obv", "stoch_k"]})
    return snap
