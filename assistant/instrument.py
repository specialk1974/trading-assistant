"""Work out what you're trading from a window title (or typed text).

Returns an Instrument with its asset class: forex, futures, commodity, index,
stock, option or crypto, plus the Yahoo Finance ticker used for free price data.

Examples it understands:
  "EURUSD 1.08512 ▲ +0.12% - TradingView"      -> forex EURUSD
  "Gold - Plus500"                              -> commodity XAUUSD
  "ESZ2026 6012.25 - TradingView", "CL1!"       -> futures
  "NASDAQ:AAPL 231.10 - TradingView", "TSLA"    -> stock
  "AAPL 250620C00190000", "TSLA 250 Call 2026-01-16", "NVDA 120P" -> option
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass


@dataclass
class Instrument:
    symbol: str                 # what we show, e.g. EURUSD, AAPL, AAPL 190C 2026-06-20
    asset_class: str            # forex | futures | commodity | index | stock | option | crypto
    yahoo: str                  # ticker for price data (underlying for options)
    name: str = ""
    # options only
    underlying: str = ""
    right: str = ""             # "call" | "put"
    strike: float | None = None
    expiry: str = ""            # YYYY-MM-DD if known

    def describe(self) -> str:
        if self.asset_class == "option":
            exp = f" expiring {self.expiry}" if self.expiry else " (expiry not given)"
            return f"{self.underlying} {self.strike:g} {self.right}{exp} (equity option on {self.underlying})"
        label = f"{self.name} " if self.name else ""
        return f"{self.symbol} ({label}{self.asset_class})".replace("( ", "(")


CURRENCIES = {"USD", "EUR", "GBP", "JPY", "CHF", "AUD", "NZD", "CAD", "SEK", "NOK",
              "DKK", "PLN", "HUF", "CZK", "TRY", "ZAR", "MXN", "SGD", "HKD", "CNH"}
CRYPTO = {"BTC", "ETH", "SOL", "XRP", "DOGE", "ADA", "BNB", "AVAX", "LINK", "LTC"}

# canonical -> (asset class, yahoo ticker, name)
NAMED = {
    "XAUUSD": ("commodity", "GC=F", "Gold"), "XAGUSD": ("commodity", "SI=F", "Silver"),
    "WTI": ("commodity", "CL=F", "WTI crude oil"), "BRENT": ("commodity", "BZ=F", "Brent crude oil"),
    "NATGAS": ("commodity", "NG=F", "Natural gas"), "COPPER": ("commodity", "HG=F", "Copper"),
    "PLATINUM": ("commodity", "PL=F", "Platinum"), "WHEAT": ("commodity", "ZW=F", "Wheat"),
    "CORN": ("commodity", "ZC=F", "Corn"), "COFFEE": ("commodity", "KC=F", "Coffee"),
    "SPX": ("index", "^GSPC", "S&P 500"), "NDX": ("index", "^NDX", "Nasdaq 100"),
    "DJI": ("index", "^DJI", "Dow Jones"), "DAX": ("index", "^GDAXI", "DAX 40"),
    "FTSE": ("index", "^FTSE", "FTSE 100"), "NIKKEI": ("index", "^N225", "Nikkei 225"),
}
ALIASES = {
    "GOLD": "XAUUSD", "XAU/USD": "XAUUSD", "SILVER": "XAGUSD", "OIL": "WTI", "CRUDE OIL": "WTI",
    "US OIL": "WTI", "USOIL": "WTI", "BRENT": "BRENT", "UKOIL": "BRENT", "NATURAL GAS": "NATGAS",
    "NAT GAS": "NATGAS", "XNGUSD": "NATGAS", "XNG/USD": "NATGAS", "NGAS": "NATGAS",
    "NATURALGAS": "NATGAS", "US NATURAL GAS": "NATGAS", "HENRY HUB": "NATGAS", "COPPER": "COPPER", "PLATINUM": "PLATINUM", "WHEAT": "WHEAT",
    "CORN": "CORN", "COFFEE": "COFFEE", "US 500": "SPX", "US500": "SPX", "S&P 500": "SPX",
    "SPX500": "SPX", "SPX": "SPX", "NASDAQ 100": "NDX", "US TECH 100": "NDX", "NAS100": "NDX",
    "US100": "NDX", "NDX": "NDX", "US30": "DJI", "DOW JONES": "DJI", "WALL STREET": "DJI",
    "DAX": "DAX", "GER40": "DAX", "GERMANY 40": "DAX", "DE40": "DAX", "FTSE": "FTSE",
    "UK100": "FTSE", "UK 100": "FTSE", "NIKKEI": "NIKKEI", "JAPAN 225": "NIKKEI",
    "BITCOIN": "BTCUSD", "ETHEREUM": "ETHUSD", "SOLANA": "SOLUSD",
}
FUTURES = {"ES": ("ES=F", "E-mini S&P 500"), "MES": ("ES=F", "Micro E-mini S&P 500"),
           "NQ": ("NQ=F", "E-mini Nasdaq 100"), "MNQ": ("NQ=F", "Micro E-mini Nasdaq"),
           "YM": ("YM=F", "E-mini Dow"), "RTY": ("RTY=F", "E-mini Russell 2000"),
           "CL": ("CL=F", "WTI crude"), "MCL": ("CL=F", "Micro WTI crude"),
           "GC": ("GC=F", "Gold"), "MGC": ("GC=F", "Micro gold"), "SI": ("SI=F", "Silver"),
           "NG": ("NG=F", "Natural gas"), "HG": ("HG=F", "Copper"), "ZB": ("ZB=F", "US 30Y bond"),
           "ZN": ("ZN=F", "US 10Y note"), "6E": ("6E=F", "Euro FX"), "6B": ("6B=F", "British pound"),
           "6J": ("6J=F", "Japanese yen"), "ZC": ("ZC=F", "Corn"), "ZW": ("ZW=F", "Wheat"),
           "ZS": ("ZS=F", "Soybeans"), "FDAX": ("^GDAXI", "DAX futures")}

# Words that look like tickers but aren't, in window titles
STOPWORDS = {"THE", "AND", "FOR", "NEW", "TAB", "PRO", "APP", "WEB", "BUY", "SELL", "LIVE",
             "DEMO", "CHART", "TRADE", "TRADING", "TRADINGVIEW", "PLUS", "GOOGLE", "CHROME",
             "EDGE", "FIREFOX", "INBOX", "MAIL", "HOME", "UNNAMED", "WATCHLIST", "ALERT",
             "USD", "EUR", "CALL", "PUT", "AXIOM", "FOMO", "OPEN", "CLOSE", "HIGH", "LOW",
             "MICROSOFT", "WINDOWS", "FILE", "EDIT", "VIEW", "HELP", "NOTEPAD", "EXPLORER",
             "ASSISTANT", "SETTINGS", "OUTLOOK", "EXCEL", "WORD", "DISCORD", "SPOTIFY", "YOUTUBE"}

_OCC = re.compile(r"\b([A-Z]{1,5})\s?(\d{2})(\d{2})(\d{2})([CP])(\d{8})\b")
_OPT = re.compile(r"\b([A-Z]{1,5})\s+\$?(\d+(?:\.\d+)?)\s?(C|P|CALLS?|PUTS?)\b"
                  r"(?:\s+(\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}(?:/\d{2,4})?))?")
_CRYPTO = re.compile(r"\b(" + "|".join(CRYPTO) + r")[/\-_ ]?(USDT|USDC|USD|EUR)?(?:\.P|PERP)?\b")
_PAIR = re.compile(r"\b([A-Z]{3,4})[/\-_ ]?([A-Z]{3})\b")
_FUT = re.compile(r"\b(" + "|".join(sorted(map(re.escape, FUTURES), key=len, reverse=True))
                  + r")([FGHJKMNQUVXZ]\d{1,4}|\d!)(?![A-Z0-9])")
_EXCH = re.compile(r"\b(NASDAQ|NYSE|AMEX|ARCA|XETR|LSE|TSX|BATS|OTC|FWB|EURONEXT)[:\s]([A-Z][A-Z0-9.]{0,6})\b")
_BARE = re.compile(r"(?:^|[\s(|])\$?([A-Z]{1,5}(?:\.[A-Z]{1,2})?)\s+[\d,]+\.\d+")  # "AAPL 231.10"


EXACT = {"NG": "NATGAS", "XNG": "NATGAS", "GAS": "NATGAS", "XAU": "XAUUSD", "XAG": "XAGUSD", "CL": "WTI"}


def detect(title: str) -> Instrument | None:
    """Return the instrument found in a window title or typed text, or None."""
    if not title:
        return None
    t = title.upper().strip()
    if t in EXACT:  # a bare platform code typed or read off a chart
        return _named(EXACT[t])
    prefixed = re.search(r"\b[A-Z]+:([A-Z0-9.!/]+)", t)  # e.g. "OANDA:EURUSD", "CME_MINI:ES1!"
    if prefixed:
        t = prefixed.group(1) + " " + t

    m = _OCC.search(t)
    if m:
        und, yy, mm, dd, cp, k = m.groups()
        return _option(und, float(k) / 1000, cp, f"20{yy}-{mm}-{dd}")
    m = _OPT.search(t)
    if m and m.group(1) not in STOPWORDS:
        return _option(m.group(1), float(m.group(2)), m.group(3)[0], _norm_date(m.group(4)))

    m = _FUT.search(t)
    if m:
        y, name = FUTURES[m.group(1)]
        return Instrument(m.group(0), "futures", y, name)

    m = _CRYPTO.search(t)
    if m and (m.group(2) or t.strip() == m.group(1)):
        a = m.group(1)
        return Instrument(a + "USD", "crypto", f"{a}-USD", a)

    for m in _PAIR.finditer(t):
        a, b = m.groups()
        if a in CRYPTO and b in {"USD", "USDT", "EUR"}:
            return Instrument(a + "USD", "crypto", f"{a}-USD", a)
        if (a + b) in NAMED:
            return _named(a + b)
        if a in CURRENCIES and b in CURRENCIES and a != b:
            return Instrument(a + b, "forex", f"{a}{b}=X", f"{a}/{b}")

    for alias in sorted(ALIASES, key=len, reverse=True):
        if re.search(r"(?<![A-Z])" + re.escape(alias) + r"(?![A-Z])", t):
            canon = ALIASES[alias]
            if canon in NAMED:
                return _named(canon)
            base = canon[:-3]
            return Instrument(canon, "crypto", f"{base}-USD", alias.title())

    m = _EXCH.search(t)
    if m:
        return _stock(m.group(2), m.group(1))
    m = _BARE.search(t)
    if m and m.group(1) not in STOPWORDS:
        return _stock(m.group(1))
    # A single typed ticker like "TSLA"
    if re.fullmatch(r"\$?[A-Z]{1,5}(\.[A-Z]{1,2})?", t) and t.lstrip("$") not in STOPWORDS:
        return _stock(t.lstrip("$"))
    return None


def _named(canon):
    cls, y, name = NAMED[canon]
    return Instrument(canon, cls, y, name)


def _stock(sym, exch=""):
    suffix = {"XETR": ".DE", "FWB": ".F", "LSE": ".L", "TSX": ".TO"}.get(exch, "")
    return Instrument(sym, "stock", sym + suffix if "." not in sym else sym, exch)


def _option(und, strike, cp, expiry):
    right = "call" if cp.startswith("C") else "put"
    label = f"{und} {strike:g}{cp[0]}" + (f" {expiry}" if expiry else "")
    return Instrument(label, "option", und, f"{right} option", und, right, strike, expiry)


def _norm_date(s):
    if not s:
        return ""
    if "-" in s:
        return s
    parts = s.split("/")
    if len(parts) == 3:
        y = parts[2] if len(parts[2]) == 4 else "20" + parts[2]
        return f"{y}-{int(parts[0]):02d}-{int(parts[1]):02d}"
    return ""  # month/day only: leave to the user


def active_window_title() -> str:
    """Title of the foreground window. Windows only; returns '' elsewhere."""
    if sys.platform != "win32":
        return ""
    import ctypes
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value
