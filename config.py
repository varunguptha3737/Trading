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
MIN_CONFLUENCE_SCORE = int(os.getenv("MIN_CONFLUENCE_SCORE", "7"))  # out of 9 indicator votes
MIN_CONFIDENCE_PCT = float(os.getenv("MIN_CONFIDENCE_PCT", "90"))  # final gate
ADX_TREND_THRESHOLD = 25.0  # below this the market is ranging → no trade
MIN_RISK_REWARD = 2.0

# ATR-based exits: SL 1.5×ATR, target 3.0×ATR → structural 1:2 R:R
ATR_MULTIPLIER_SL = 1.5
ATR_MULTIPLIER_TARGET = 3.0

# Confidence blend: technical confluence vs LLM validation
TECHNICAL_WEIGHT = 0.70
LLM_WEIGHT = 0.30
NEWS_CATALYST_BOOST = 5.0  # pct points added when a strong aligned catalyst exists
LLM_NEUTRAL_CONFIDENCE = 50.0  # assumed when LLM is unavailable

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

# Expected holding period per timeframe (shown with every signal)
TIMEFRAME_HOLDING = {
    "intraday": "same day (exit by 15:15 IST)",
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
