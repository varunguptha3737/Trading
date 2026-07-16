"""Market data layer: yfinance OHLCV (primary) with a direct Yahoo chart-API
fallback (plain requests — survives environments where yfinance's curl_cffi
backend can't do TLS), retry, validation, cache, and optional nsepython
real-time quotes. All network I/O for price data lives here."""

import time
from datetime import datetime

import pandas as pd
import requests
from tenacity import retry, stop_after_attempt, wait_exponential

import config
from data import cache
from utils.logger import get_logger

log = get_logger("data.fetcher")

OHLCV_COLS = ["Open", "High", "Low", "Close", "Volume"]

_BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
               "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36")
_session: requests.Session | None = None


def _http() -> requests.Session:
    global _session
    if _session is None:
        _session = requests.Session()
        _session.headers["User-Agent"] = _BROWSER_UA
    return _session


def _download_yfinance(symbol: str, period: str, interval: str) -> pd.DataFrame:
    import yfinance as yf

    df = yf.Ticker(symbol).history(period=period, interval=interval, auto_adjust=True)
    if df is None or df.empty:
        raise ValueError(f"yfinance empty response for {symbol}")
    return df


def _download_chart_api(symbol: str, period: str, interval: str) -> pd.DataFrame:
    """Direct Yahoo v8 chart API. Backs off on 429 (shared-IP rate limits)."""
    url = f"https://query2.finance.yahoo.com/v8/finance/chart/{symbol}"
    params = {"range": period, "interval": interval, "events": "div,splits"}
    last_status = None
    for attempt in range(4):
        resp = _http().get(url, params=params, timeout=25)
        last_status = resp.status_code
        if resp.status_code == 200:
            break
        if resp.status_code == 429:
            wait = 15 * (attempt + 1)
            log.info(f"{symbol}: Yahoo rate limit, backing off {wait}s")
            time.sleep(wait)
            continue
        resp.raise_for_status()
    else:
        raise ValueError(f"chart API gave {last_status} for {symbol}")

    result = resp.json()["chart"]["result"][0]
    quote = result["indicators"]["quote"][0]
    df = pd.DataFrame(
        {
            "Open": quote["open"], "High": quote["high"], "Low": quote["low"],
            "Close": quote["close"], "Volume": quote["volume"],
        },
        index=pd.to_datetime(result["timestamp"], unit="s"),
    )
    df.dropna(subset=["Close"], inplace=True)
    if df.empty:
        raise ValueError(f"chart API empty data for {symbol}")
    return df


@retry(stop=stop_after_attempt(2), wait=wait_exponential(multiplier=2, min=2, max=8), reraise=True)
def _download(symbol: str, period: str, interval: str) -> pd.DataFrame:
    try:
        return _download_yfinance(symbol, period, interval)
    except Exception as exc:
        log.debug(f"{symbol}: yfinance failed ({exc}), trying direct chart API")
        return _download_chart_api(symbol, period, interval)


def _drop_partial_bar(df: pd.DataFrame, symbol: str) -> pd.DataFrame:
    """Drop the last row when it is today's still-forming candle. A daily bar
    stamped with the current date in its own market timezone is by definition
    in progress (GC=F trades nearly 24h, so the 08:45 IST pre-market run always
    sees a live gold bar; NSE symbols hit this on intraday re-runs). Indicators
    must only ever read completed candles."""
    if df is None or df.empty:
        return df
    last = df.index[-1]
    if not hasattr(last, "date"):
        return df
    now = datetime.now(tz=getattr(last, "tzinfo", None))
    if last.date() >= now.date():
        log.debug(f"{symbol}: dropping in-progress bar dated {last.date()}")
        return df.iloc[:-1]
    return df


def validate_ohlcv(df: pd.DataFrame, symbol: str, min_rows: int = config.MIN_CANDLES_REQUIRED) -> bool:
    if df is None or df.empty:
        log.warning(f"{symbol}: no data")
        return False
    missing = [c for c in OHLCV_COLS if c not in df.columns]
    if missing:
        log.warning(f"{symbol}: missing columns {missing}")
        return False
    if len(df) < min_rows:
        log.warning(f"{symbol}: only {len(df)} candles (< {min_rows} required for EMA-200)")
        return False
    if df["Close"].isna().mean() > 0.05:
        log.warning(f"{symbol}: >5% NaN closes")
        return False
    return True


def fetch_ohlcv(
    symbol: str,
    period: str = config.DATA_PERIOD,
    interval: str = config.DATA_INTERVAL,
    use_cache: bool = True,
) -> pd.DataFrame | None:
    if use_cache:
        cached = cache.load(symbol, interval)
        if cached is not None and validate_ohlcv(cached, symbol):
            return cached
    try:
        df = _download(symbol, period, interval)
    except Exception as exc:
        log.error(f"{symbol}: fetch failed after retries: {exc}")
        return None
    df = df[[c for c in OHLCV_COLS if c in df.columns]].copy()
    df.dropna(subset=["Close"], inplace=True)
    df = _drop_partial_bar(df, symbol)
    if not validate_ohlcv(df, symbol):
        return None
    cache.save(symbol, interval, df)
    return df


def fetch_gold() -> tuple[str, pd.DataFrame | None]:
    """Waterfall through gold tickers; GC=F (COMEX) is the primary MCX proxy."""
    for sym in config.GOLD_SYMBOLS + ["GOLD.MCX", "GOLDPETAL.MCX"]:
        # Indices/futures have fewer candles requirements identical to stocks
        df = fetch_ohlcv(sym)
        if df is not None:
            log.info(f"gold data source: {sym} ({len(df)} candles)")
            return sym, df
    log.error("all gold data sources failed")
    return "GC=F", None


def get_nifty_regime() -> str:
    """Market regime filter: BULLISH / BEARISH / NEUTRAL from Nifty vs EMA-200."""
    df = fetch_ohlcv(config.NIFTY_INDEX)
    if df is None:
        return "NEUTRAL"
    close = df["Close"]
    ema200 = close.ewm(span=200, adjust=False).mean().iloc[-1]
    ema50 = close.ewm(span=50, adjust=False).mean().iloc[-1]
    last = close.iloc[-1]
    if last > ema200 and last > ema50:
        return "BULLISH"
    if last < ema200 and last < ema50:
        return "BEARISH"
    return "NEUTRAL"


def fetch_nse_quote(symbol: str) -> dict | None:
    """Real-time NSE quote via nsepython (optional — returns None on any failure)."""
    try:
        from nsepython import nse_eq

        plain = symbol.replace(".NS", "")
        data = nse_eq(plain)
        price_info = data.get("priceInfo", {}) if isinstance(data, dict) else {}
        ltp = price_info.get("lastPrice")
        if ltp:
            return {"ltp": float(ltp), "change_pct": price_info.get("pChange")}
    except Exception as exc:
        log.debug(f"{symbol}: nsepython quote unavailable ({exc})")
    return None


def fetch_all(watchlist: list[str]) -> dict[str, pd.DataFrame]:
    """Batch fetch; one symbol's failure never stops the others."""
    out: dict[str, pd.DataFrame] = {}
    for sym in watchlist:
        try:
            if sym in config.GOLD_SYMBOLS:
                actual, df = fetch_gold()
                if df is not None:
                    out[actual] = df
            else:
                df = fetch_ohlcv(sym)
                if df is not None:
                    out[sym] = df
        except Exception as exc:
            log.error(f"{sym}: unexpected fetch error: {exc}")
        time.sleep(config.FETCH_DELAY)
    log.info(f"fetched {len(out)}/{len(watchlist)} symbols")
    return out
