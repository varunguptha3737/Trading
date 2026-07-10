"""Free news sources per symbol: Google News RSS (parsed with stdlib XML —
no feedparser dependency) + yfinance news. Everything degrades gracefully —
no headline is ever worth crashing a run."""

import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import httpx

import config
from utils.logger import get_logger

log = get_logger("news.fetcher")

MAX_HEADLINES = 10
MAX_AGE_DAYS = 3


def fetch_google_news(symbol: str) -> list[dict]:
    """Google News RSS — free, no API key. Query uses the company name."""
    try:
        name = config.COMPANY_NAMES.get(symbol, symbol.replace(".NS", ""))
        q = urllib.parse.quote(f"{name} stock India")
        url = f"https://news.google.com/rss/search?q={q}&hl=en-IN&gl=IN&ceid=IN:en"
        resp = httpx.get(url, timeout=15.0, follow_redirects=True)
        resp.raise_for_status()
        root = ET.fromstring(resp.text)
        cutoff = datetime.now(timezone.utc) - timedelta(days=MAX_AGE_DAYS)
        items = []
        for item in root.iter("item"):
            title = (item.findtext("title") or "").strip()
            if not title:
                continue
            published = None
            pub_raw = item.findtext("pubDate")
            if pub_raw:
                try:
                    published = parsedate_to_datetime(pub_raw)
                    if published < cutoff:
                        continue
                except (TypeError, ValueError):
                    pass
            items.append({
                "title": title,
                "source": "GoogleNews",
                "published": published.isoformat() if published else None,
            })
            if len(items) >= MAX_HEADLINES:
                break
        return items
    except Exception as exc:
        log.debug(f"{symbol}: google news failed ({exc})")
        return []


def fetch_yfinance_news(symbol: str) -> list[dict]:
    try:
        import yfinance as yf

        raw = yf.Ticker(symbol).news or []
        items = []
        for n in raw[:MAX_HEADLINES]:
            content = n.get("content", n)  # yfinance >=0.2.50 nests under "content"
            title = content.get("title", "")
            if title:
                items.append({"title": title, "source": "yfinance", "published": content.get("pubDate")})
        return items
    except Exception as exc:
        log.debug(f"{symbol}: yfinance news failed ({exc})")
        return []


def fetch_headlines(symbol: str) -> list[str]:
    """Deduplicated recent headlines for a symbol (best effort)."""
    seen, out = set(), []
    for item in fetch_google_news(symbol) + fetch_yfinance_news(symbol):
        key = item["title"].strip().lower()
        if key and key not in seen:
            seen.add(key)
            out.append(item["title"].strip())
    return out[:MAX_HEADLINES]
