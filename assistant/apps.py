"""Trading apps the panel knows. Picking one tells the scanner which window to grab and
how to read it."""

AUTO = "Auto-detect"

APPS = {
    "TradingView": {
        "match": ["tradingview"],
        "kind": "markets",
        "hint": "This is TradingView. The symbol (often EXCHANGE:SYMBOL) and the interval are at the "
                "top-left of the chart; the last price is on the right price scale.",
    },
    "Plus500": {
        "match": ["plus500"],
        "kind": "markets",
        "hint": "This is Plus500 (CFDs). The instrument name is in the chart header and the "
                "instrument list; Buy/Sell prices are CFD quotes and can differ slightly from "
                "futures/spot data, so use the prices on screen for levels. The chart timeframe "
                "is in the chart toolbar.",
    },
    "Axiom": {
        "match": ["axiom"],
        "kind": "memecoin",
        "hint": "This is Axiom (Solana memecoin trading). Read the token name and ticker, market "
                "cap, price, liquidity, holders, top-10 holder %, dev holdings, volume, age and "
                "the chart timeframe from the screen.",
    },
    "pump.fun": {
        "match": ["pump.fun", "pump fun", "pumpfun"],
        "kind": "memecoin",
        "hint": "This is pump.fun (Solana memecoin launchpad). Read the token name and ticker, "
                "market cap, bonding-curve progress, holder distribution, replies, creator and "
                "the chart timeframe from the screen.",
    },
    "FOMO": {
        "match": ["fomo"],
        "kind": "memecoin",
        "hint": "This is the FOMO app (memecoin trading). Read the token name and ticker, market "
                "cap, price, liquidity, holders and the chart timeframe from the screen.",
    },
}

NAMES = [AUTO] + list(APPS)


def get(name: str) -> dict | None:
    return APPS.get(name)


def title_matches(name: str, title: str) -> bool:
    app = APPS.get(name)
    return bool(app) and any(m in title.lower() for m in app["match"])


def detect_app(text: str) -> str | None:
    """Which known app a window title (or the AI's 'platform' answer) belongs to."""
    t = (text or "").lower()
    for name, app in APPS.items():
        if any(m in t for m in app["match"]) or name.lower() in t:
            return name
    return None


GENERAL_HINT = ("Recognise which platform this is from its layout, then read it accordingly. " +
                " ".join(f"{n}: {a['hint']}" for n, a in APPS.items()) +
                " Other platforms (MetaTrader, IG, eToro, brokers' web apps, DEX screeners): the symbol "
                "is usually in the chart header or tab title and the timeframe in the chart toolbar. "
                "Ignore any window that isn't a trading chart (file managers, archive tools, chat apps).")
