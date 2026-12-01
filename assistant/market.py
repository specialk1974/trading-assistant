"""Free 'what's hot' snapshot: biggest movers, trending coins and broad headlines (cached 5 min)."""
from __future__ import annotations

import json
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from . import news

UA = {"User-Agent": "Mozilla/5.0 TradingAssistant"}
WATCH = {  # yahoo ticker -> label
    "^GSPC": "S&P 500", "^NDX": "Nasdaq 100", "^DJI": "Dow", "^GDAXI": "DAX", "^FTSE": "FTSE 100",
    "^N225": "Nikkei", "GC=F": "Gold", "SI=F": "Silver", "CL=F": "WTI oil", "NG=F": "Nat gas",
    "HG=F": "Copper", "EURUSD=X": "EUR/USD", "GBPUSD=X": "GBP/USD", "USDJPY=X": "USD/JPY",
    "DX-Y.NYB": "US dollar index", "^TNX": "US 10Y yield", "BTC-USD": "Bitcoin", "ETH-USD": "Ethereum",
    "SOL-USD": "Solana", "XRP-USD": "XRP", "DOGE-USD": "Dogecoin", "NVDA": "Nvidia", "TSLA": "Tesla",
    "AAPL": "Apple", "MSFT": "Microsoft", "AMZN": "Amazon", "META": "Meta", "GOOGL": "Alphabet",
    "AMD": "AMD", "PLTR": "Palantir", "COIN": "Coinbase", "MSTR": "MicroStrategy",
}
HOT_WORDS = ("hot", "moving", "movers", "trending", "overview", "market today", "markets today",
             "what's up", "whats up", "gainers", "losers", "pumping", "dumping", "biggest", "happening",
             "opportunit", "what should i trade", "what to trade", "best trade", "watch today")
_cache: dict[str, tuple[float, object]] = {}
TTL = 300


def wants_snapshot(question: str) -> bool:
    q = question.lower()
    return any(w in q for w in HOT_WORDS)


def _cached(key, fn):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < TTL:
        return hit[1]
    val = fn()
    _cache[key] = (time.time(), val)
    return val


def movers() -> list[dict]:
    import yfinance as yf
    df = yf.download(list(WATCH), period="5d", interval="1d", progress=False, auto_adjust=True,
                     threads=True, timeout=10)["Close"]
    out = []
    for t, label in WATCH.items():
        try:
            s = df[t].dropna()
            if len(s) >= 2:
                out.append({"name": label, "ticker": t, "last": float(s.iloc[-1]),
                            "change_pct": float((s.iloc[-1] / s.iloc[-2] - 1) * 100)})
        except Exception:
            pass
    return sorted(out, key=lambda r: abs(r["change_pct"]), reverse=True)


def stock_gainers_losers() -> dict:
    import yfinance as yf
    res = {}
    for key in ("day_gainers", "day_losers", "most_actives"):
        try:
            q = yf.screen(key, count=6)
            res[key] = [{"symbol": r.get("symbol"), "name": r.get("shortName"),
                         "change_pct": round(r.get("regularMarketChangePercent") or 0, 2)}
                        for r in q.get("quotes", [])]
        except Exception:
            pass
    return res


def trending_coins() -> list[dict]:
    req = urllib.request.Request("https://api.coingecko.com/api/v3/search/trending", headers=UA)
    with urllib.request.urlopen(req, timeout=8) as r:
        data = json.loads(r.read())
    out = []
    for c in data.get("coins", [])[:10]:
        i = c.get("item", {})
        d = i.get("data", {}) or {}
        ch = (d.get("price_change_percentage_24h") or {}).get("usd")
        out.append({"name": i.get("name"), "symbol": i.get("symbol"), "rank": i.get("market_cap_rank"),
                    "change_24h_pct": round(ch, 1) if isinstance(ch, (int, float)) else None,
                    "market_cap": d.get("market_cap")})
    return out


def broad_headlines() -> list[dict]:
    items = []
    for q, days in (("stock market OR Wall Street", 1), ("Fed OR ECB OR inflation OR jobs OR GDP", 2),
                    ("tariffs OR election OR sanctions OR geopolitics markets", 2),
                    ("bitcoin OR crypto OR ethereum", 1), ("memecoin OR solana memecoin OR pump.fun", 2),
                    ("oil OR gold prices", 1), ("earnings stock surges OR plunges", 1)):
        try:
            items += news.google_news(q, days=days, limit=6)
        except Exception:
            pass
    seen, out = set(), []
    for i in items:
        if i["title"] not in seen:
            seen.add(i["title"])
            out.append(i)
    return out[:40]


def snapshot() -> str:
    """Text block with everything above. Each source is optional and capped at a few seconds."""
    jobs = {"movers": movers, "stocks": stock_gainers_losers, "coins": trending_coins,
            "news": broad_headlines}
    res = {}
    pool = ThreadPoolExecutor(len(jobs))
    futs = {k: pool.submit(_cached, k, fn) for k, fn in jobs.items()}
    for k, f in futs.items():
        try:
            res[k] = f.result(timeout=12)
        except Exception:
            res[k] = None
    pool.shutdown(wait=False)
    parts = ["MARKET SNAPSHOT (live, free sources; changes vs previous close)"]
    if res.get("movers"):
        parts.append("Biggest moves across markets:\n" + "\n".join(
            f"- {m['name']}: {m['change_pct']:+.2f}% (last {m['last']:.5g})" for m in res["movers"][:18]))
    st = res.get("stocks") or {}
    for key, label in (("day_gainers", "US top gainers"), ("day_losers", "US top losers"),
                       ("most_actives", "US most active")):
        if st.get(key):
            parts.append(f"{label}: " + ", ".join(f"{r['symbol']} {r['change_pct']:+.1f}%" for r in st[key]))
    if res.get("coins"):
        parts.append("Trending coins on CoinGecko (incl. memecoins): " + ", ".join(
            f"{c['name']} ({c['symbol']})" + (f" {c['change_24h_pct']:+.1f}% 24h" if c["change_24h_pct"] is not None else "")
            for c in res["coins"]))
    if res.get("news"):
        parts.append("Headlines:\n" + news.as_text(res["news"]))
    return "\n\n".join(parts) if len(parts) > 1 else "(market data couldn't be fetched right now)"


TOPIC_QUERIES = {
    "Stocks": "stock market movers", "Forex": "forex dollar euro yen currency", "Commodities":
    "gold OR oil OR copper prices", "Indices": "S&P 500 OR Nasdaq OR Dow futures", "Futures":
    "futures market", "Options": "options market volatility VIX earnings", "Crypto":
    "bitcoin OR ethereum OR crypto market", "Memecoins": "memecoin OR solana memecoin OR pump.fun",
    "Tech & AI": "AI stocks OR Nvidia OR Microsoft", "Semiconductors": "chip stocks semiconductors",
    "Energy & oil": "energy stocks oil", "Banks & finance": "bank stocks", "Healthcare & biotech":
    "biotech OR pharma stocks", "EVs & autos": "Tesla OR EV stocks", "Defence": "defense stocks",
    "Consumer & retail": "retail stocks consumer", "Mining & materials": "mining stocks",
    "Real estate": "real estate stocks REIT",
}


def topic_headlines(topics: list[str]) -> str:
    """Recent headlines for the trader's own markets and sectors."""
    qs = [TOPIC_QUERIES[t] for t in topics if t in TOPIC_QUERIES][:8]
    if not qs:
        return ""
    pool = ThreadPoolExecutor(len(qs))
    futs = [pool.submit(news.google_news, q, 1, 4) for q in qs]
    items, seen = [], set()
    for f in futs:
        try:
            for i in f.result(timeout=8):
                if i["title"] not in seen:
                    seen.add(i["title"])
                    items.append(i)
        except Exception:
            pass
    pool.shutdown(wait=False)
    return news.as_text(items[:30]) if items else ""


def watchlist_quotes(symbols: list[str]) -> str:
    """Last price and day change for the trader's watchlist."""
    if not symbols:
        return ""
    from . import instrument
    import yfinance as yf
    tickers = {}
    for s in symbols[:15]:
        inst = instrument.detect(s)
        if inst and inst.yahoo:
            tickers[inst.yahoo] = s
    if not tickers:
        return ""
    df = yf.download(list(tickers), period="5d", interval="1d", progress=False, auto_adjust=True,
                     threads=True, timeout=10)["Close"]
    rows = []
    for t, s in tickers.items():
        try:
            col = df[t] if hasattr(df, "columns") and t in df.columns else df
            c = col.dropna()
            if len(c) >= 2:
                rows.append(f"- {s}: {float(c.iloc[-1]):.5g} ({float((c.iloc[-1] / c.iloc[-2] - 1) * 100):+.2f}% on the day)")
        except Exception:
            pass
    return "\n".join(rows)
