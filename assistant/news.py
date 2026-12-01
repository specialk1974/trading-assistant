"""Free headlines, no API key: Google News RSS + Yahoo Finance news.

Used for the free (Gemini) mode, which has no built-in web search.
"""
from __future__ import annotations

import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) TradingAssistant/1.0"}
_cache: dict[str, tuple[float, list[dict]]] = {}
CACHE_SECONDS = 600

# Extra search words per asset class so headlines are about what moves the price
CONTEXT = {
    "forex": "central bank OR inflation OR rates OR economy",
    "commodity": "price OR supply OR OPEC OR demand",
    "futures": "market OR Fed OR economy",
    "index": "stocks OR market OR Fed",
    "stock": "shares OR earnings OR stock",
    "option": "shares OR earnings OR stock",
    "crypto": "crypto OR price OR regulation",
}


def google_news(query: str, days: int = 3, limit: int = 12) -> list[dict]:
    q = urllib.parse.quote(f"{query} when:{days}d")
    url = f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=6) as r:
        root = ET.fromstring(r.read())
    out = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        src = item.find("source")
        try:
            when = parsedate_to_datetime(item.findtext("pubDate") or "").strftime("%Y-%m-%d %H:%M UTC")
        except (TypeError, ValueError):
            when = ""
        out.append({"title": title, "source": src.text if src is not None else "", "date": when})
        if len(out) >= limit:
            break
    return out


def yahoo_news(ticker: str, limit: int = 8) -> list[dict]:
    import yfinance as yf
    out = []
    for n in (yf.Ticker(ticker).news or [])[:limit]:
        c = n.get("content", n)  # yfinance changed shape over versions
        title = c.get("title", "")
        prov = c.get("provider", {})
        src = prov.get("displayName", "") if isinstance(prov, dict) else c.get("publisher", "")
        out.append({"title": title, "source": src or "Yahoo Finance", "date": c.get("pubDate", "")})
    return out


def headlines(inst) -> list[dict]:
    """Recent headlines for an instrument (cached 10 minutes). Never raises."""
    key = inst.symbol
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    name = inst.name if inst.asset_class not in ("stock", "option") else ""
    topic = inst.underlying or inst.symbol
    if inst.asset_class == "forex":
        topic = f"{inst.symbol[:3]}/{inst.symbol[3:]} OR \"{inst.symbol}\""
    elif name and inst.asset_class != "crypto":
        topic = f"\"{name}\""
    items: list[dict] = []
    for fetch in (lambda: google_news(f"{topic} {CONTEXT.get(inst.asset_class, '')}"),
                  lambda: google_news("Fed OR ECB OR inflation OR jobs report OR tariffs", days=2, limit=6),
                  lambda: yahoo_news(inst.yahoo)):
        try:
            items += fetch()
        except Exception:
            pass
    seen, uniq = set(), []
    for i in items:
        if i["title"] and i["title"] not in seen:
            seen.add(i["title"])
            uniq.append(i)
    _cache[key] = (time.time(), uniq)
    return uniq


def as_text(items: list[dict]) -> str:
    if not items:
        return "(no headlines could be fetched)"
    return "\n".join(f"- {i['title']} ({i['source']}, {i['date']})" for i in items)


NEWS_WORDS = ("news", "today", "headline", "happening", "event", "fed", "ecb", "inflation", "cpi",
              "jobs", "election", "tariff", "war", "politic", "econom", "earnings", "moving", "why is",
              "why did", "this week", "summary", "summarise", "summarize", "update")


def wants_news(question: str) -> bool:
    q = question.lower()
    return any(w in q for w in NEWS_WORDS)


def cached(inst) -> list[dict] | None:
    hit = _cache.get(inst.symbol)
    return hit[1] if hit and time.time() - hit[0] < CACHE_SECONDS else None


def market_headlines(question: str, inst=None) -> list[dict]:
    """General market/political headlines (plus the instrument's own, if cached). Never raises."""
    key = "__market__"
    hit = _cache.get(key)
    items = hit[1] if hit and time.time() - hit[0] < CACHE_SECONDS else None
    if items is None:
        items = []
        for q, days in (("stock market OR Wall Street OR shares", 1),
                        ("Fed OR ECB OR inflation OR jobs report OR GDP", 2),
                        ("tariffs OR election OR sanctions OR geopolitics markets", 2)):
            try:
                items += google_news(q, days=days, limit=8)
            except Exception:
                pass
        _cache[key] = (time.time(), items)
    own = cached(inst) if inst else None
    seen, out = set(), []
    for i in (own or []) + items:
        if i["title"] not in seen:
            seen.add(i["title"])
            out.append(i)
    return out[:30]
