"""Central configuration — every tunable parameter lives here."""

import os

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(BASE_DIR, "data", "cache")
REPORTS_DIR = os.path.join(BASE_DIR, "reports")

# ── API keys ──────────────────────────────────────────────────────────────
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

# Free-tier model cascade (first that answers wins)
OPENROUTER_MODELS = [
    "nvidia/llama-3.1-nemotron-70b-instruct:free",
    "meta-llama/llama-3.3-70b-instruct:free",
    "deepseek/deepseek-r1:free",
    "mistralai/mistral-7b-instruct:free",
]
GROQ_MODELS = ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"]

LLM_TIMEOUT = 30.0  # seconds per call

# ── Signal thresholds ─────────────────────────────────────────────────────
# Tiered emission: both tiers are reported, honestly labeled. Confidence is the
# weighted indicator agreement (0-100), shifted by the LLM verdict and news.
MIN_CONFIDENCE_STRONG = float(os.getenv("MIN_CONFIDENCE_STRONG", "70"))
MIN_CONFIDENCE_MODERATE = float(os.getenv("MIN_CONFIDENCE_MODERATE", "55"))
ADX_TREND_THRESHOLD = 20.0  # at/above this the momentum scorers read trend-following
ADX_MIN_TRADEABLE = 15.0    # below this the market is dead — no trade
MIN_RISK_REWARD = 1.5

# Weighted confluence: correlated momentum oscillators (RSI/Bollinger/Stochastic
# all measure the same thing) weigh less than trend and volume evidence.
INDICATOR_WEIGHTS = {
    "EMA_TREND": 2.0,
    "MACD": 1.5,
    "ADX": 1.5,
    "VOLUME": 1.25,
    "RSI": 1.0,
    "PIVOTS": 1.0,
    "BOLLINGER": 0.75,
    "STOCHASTIC": 0.75,
}

# ATR volatility feasibility band (% of price) — outside it, no trade
ATR_MIN_PCT = 0.3
ATR_MAX_PCT = 5.0

# Exits: stop behind the recent swing (± a small ATR buffer), clamped to an ATR
# band; plain ATR multiples remain the fallback when no valid swing exists.
SWING_LOOKBACK = 10
ATR_STOP_BUFFER = 0.25     # ATRs beyond the swing level
ATR_STOP_MIN_MULT = 1.0    # stop never tighter than 1×ATR
ATR_STOP_MAX_MULT = 2.5    # stop never wider than 2.5×ATR
ATR_MULTIPLIER_SL = 1.5    # fallback stop distance
ATR_MULTIPLIER_TARGET = 3.0  # fallback target distance

# LLM verdict shifts confidence additively by at most ± this many points —
# an unreachable LLM shifts nothing instead of capping the final score.
LLM_MAX_ADJUST = 15.0
NEWS_CATALYST_BOOST = 5.0  # pct points added when a strong aligned catalyst exists
LLM_NEUTRAL_CONFIDENCE = 50.0  # assumed when LLM is unavailable (maps to zero shift)

# Position sizing (suggestion only — this bot never places orders)
CAPITAL = float(os.getenv("CAPITAL", "100000"))
RISK_PER_TRADE_PCT = float(os.getenv("RISK_PER_TRADE_PCT", "1.0"))

# ── Data ──────────────────────────────────────────────────────────────────
DATA_PERIOD = "1y"  # EMA-200 needs 200+ daily candles
DATA_INTERVAL = "1d"
MIN_CANDLES_REQUIRED = 210
CACHE_MAX_AGE_HOURS = 4
FETCH_DELAY = 0.4  # seconds between yfinance calls (rate limiting)

# ── Watchlist ─────────────────────────────────────────────────────────────
NSE_STOCKS = [
    "RELIANCE.NS", "TCS.NS", "INFY.NS", "HDFCBANK.NS", "ICICIBANK.NS",
    "SBIN.NS", "BHARTIARTL.NS", "ITC.NS", "LT.NS", "AXISBANK.NS",
    "KOTAKBANK.NS", "BAJFINANCE.NS", "ASIANPAINT.NS", "MARUTI.NS",
    "HINDUNILVR.NS", "TITAN.NS", "WIPRO.NS", "BHEL.NS", "TMPV.NS",
    "TATASTEEL.NS", "SUNPHARMA.NS", "NTPC.NS",
]
# COMEX gold futures — 98%+ correlated with MCX Gold; best free data quality.
# Waterfall in the fetcher tries MCX-native tickers first when available.
GOLD_SYMBOLS = ["GC=F"]
NIFTY_INDEX = "^NSEI"

FULL_WATCHLIST = GOLD_SYMBOLS + NSE_STOCKS

EXCHANGE_MAP = {".NS": "NSE", ".BO": "BSE", "GC=F": "COMEX/MCX", "^NSEI": "NSE"}

# Human names for news queries
COMPANY_NAMES = {
    "RELIANCE.NS": "Reliance Industries", "TCS.NS": "Tata Consultancy Services",
    "INFY.NS": "Infosys", "HDFCBANK.NS": "HDFC Bank", "ICICIBANK.NS": "ICICI Bank",
    "SBIN.NS": "State Bank of India", "BHARTIARTL.NS": "Bharti Airtel", "ITC.NS": "ITC Limited",
    "LT.NS": "Larsen Toubro", "AXISBANK.NS": "Axis Bank", "KOTAKBANK.NS": "Kotak Mahindra Bank",
    "BAJFINANCE.NS": "Bajaj Finance", "ASIANPAINT.NS": "Asian Paints", "MARUTI.NS": "Maruti Suzuki",
    "HINDUNILVR.NS": "Hindustan Unilever", "TITAN.NS": "Titan Company", "WIPRO.NS": "Wipro",
    "BHEL.NS": "BHEL", "TMPV.NS": "Tata Motors Passenger Vehicles", "TATASTEEL.NS": "Tata Steel",
    "SUNPHARMA.NS": "Sun Pharma", "NTPC.NS": "NTPC",
    "GC=F": "Gold price MCX India",
}

# Expected holding period per timeframe (shown with every signal).
# Signals come from daily candles, so "intraday" would be dishonest — the
# shortest honest horizon is a multi-day swing.
TIMEFRAME_HOLDING = {
    "swing": "2-5 trading days",
    "positional": "1-3 weeks",
}

# ── Scheduler (IST) ───────────────────────────────────────────────────────
TIMEZONE = "Asia/Kolkata"
ANALYSIS_HOUR, ANALYSIS_MINUTE = 8, 45  # pre-market run (market opens 9:15 IST)


def exchange_for(symbol: str) -> str:
    if symbol in EXCHANGE_MAP:
        return EXCHANGE_MAP[symbol]
    for suffix, exch in EXCHANGE_MAP.items():
        if symbol.endswith(suffix):
            return exch
    return "NSE"
