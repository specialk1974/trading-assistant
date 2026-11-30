"""Free price data (Yahoo Finance) and a set of classic strategy signals.

Each strategy returns a vote: +1 long, -1 short, 0 neutral, with a reason.
Stop loss and target are ATR-based and snapped to nearby swing levels.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import date

import numpy as np
import pandas as pd

TIMEFRAMES = {  # label -> (yahoo interval, lookback period)
    "15m": ("15m", "30d"),
    "1h": ("60m", "180d"),
    "1D": ("1d", "2y"),
    "1W": ("1wk", "10y"),
}


@dataclass
class Signal:
    strategy: str
    vote: int
    detail: str


@dataclass
class Report:
    ticker: str
    timeframe: str
    last_price: float
    as_of: str
    signals: list[Signal]
    score: int
    indicators: dict
    levels: dict
    long_plan: dict
    short_plan: dict
    option: dict = field(default_factory=dict)

    def to_dict(self):
        d = asdict(self)
        d["signals"] = [asdict(s) for s in self.signals]
        return d


def fetch(ticker: str, timeframe: str = "1D") -> pd.DataFrame:
    import yfinance as yf
    interval, period = TIMEFRAMES[timeframe]
    df = yf.Ticker(ticker).history(period=period, interval=interval, auto_adjust=True, timeout=15)
    if df.empty:
        raise ValueError(f"No price data for {ticker} on {timeframe}.")
    return df[["Open", "High", "Low", "Close", "Volume"]].dropna()


# ---------- indicators ----------
def rsi(c: pd.Series, n=14):
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def atr(df, n=14):
    pc = df.Close.shift()
    tr = pd.concat([df.High - df.Low, (df.High - pc).abs(), (df.Low - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def adx(df, n=14):
    up, dn = df.High.diff(), -df.Low.diff()
    pdm = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), df.index)
    mdm = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), df.index)
    a = atr(df, n)
    pdi = 100 * pdm.ewm(alpha=1 / n, adjust=False).mean() / a
    mdi = 100 * mdm.ewm(alpha=1 / n, adjust=False).mean() / a
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return dx.ewm(alpha=1 / n, adjust=False).mean()


def swings(df, k=5, count=3):
    """Recent swing highs/lows (local extremes over +-k bars)."""
    h, l = df.High, df.Low
    hi = h[(h == h.rolling(2 * k + 1, center=True).max())].dropna()
    lo = l[(l == l.rolling(2 * k + 1, center=True).min())].dropna()
    return list(hi.tail(count)), list(lo.tail(count))


# ---------- strategies ----------
def analyse(df: pd.DataFrame, ticker: str, timeframe: str) -> Report:
    if len(df) < 60:
        raise ValueError("Not enough price history for the strategies (need 60+ bars).")
    c = df.Close
    last = float(c.iloc[-1])
    sma20, sma50 = c.rolling(20).mean(), c.rolling(50).mean()
    sma200 = c.rolling(200).mean() if len(c) >= 200 else pd.Series(np.nan, c.index)
    ema12, ema26 = c.ewm(span=12, adjust=False).mean(), c.ewm(span=26, adjust=False).mean()
    macd = ema12 - ema26
    macd_sig = macd.ewm(span=9, adjust=False).mean()
    r = rsi(c)
    a = atr(df)
    ad = adx(df)
    bb_mid, bb_sd = sma20, c.rolling(20).std()
    don_hi, don_lo = df.High.rolling(20).max().shift(), df.Low.rolling(20).min().shift()

    sig: list[Signal] = []

    # 1. Trend following: price vs 50/200 SMA
    if not np.isnan(sma200.iloc[-1]):
        if last > sma50.iloc[-1] > sma200.iloc[-1]:
            sig.append(Signal("Trend (50/200 SMA)", 1, "Price above 50 SMA, 50 above 200: uptrend"))
        elif last < sma50.iloc[-1] < sma200.iloc[-1]:
            sig.append(Signal("Trend (50/200 SMA)", -1, "Price below 50 SMA, 50 below 200: downtrend"))
        else:
            sig.append(Signal("Trend (50/200 SMA)", 0, "Moving averages mixed: no clear trend"))
    else:
        v = 1 if last > sma50.iloc[-1] else -1
        sig.append(Signal("Trend (50 SMA)", v, f"Price {'above' if v > 0 else 'below'} 50 SMA"))

    # 2. MA crossover 20/50
    cross_up = (sma20 > sma50) & (sma20.shift() <= sma50.shift())
    cross_dn = (sma20 < sma50) & (sma20.shift() >= sma50.shift())
    recent = slice(-10, None)
    if cross_up.iloc[recent].any():
        sig.append(Signal("MA crossover 20/50", 1, "20 SMA crossed above 50 SMA in last 10 bars"))
    elif cross_dn.iloc[recent].any():
        sig.append(Signal("MA crossover 20/50", -1, "20 SMA crossed below 50 SMA in last 10 bars"))
    else:
        v = 1 if sma20.iloc[-1] > sma50.iloc[-1] else -1
        sig.append(Signal("MA crossover 20/50", 0, f"No fresh cross; 20 SMA {'above' if v > 0 else 'below'} 50"))

    # 3. MACD momentum
    hist = macd - macd_sig
    if hist.iloc[-1] > 0 and hist.iloc[-1] > hist.iloc[-2]:
        sig.append(Signal("MACD", 1, "MACD above signal and rising"))
    elif hist.iloc[-1] < 0 and hist.iloc[-1] < hist.iloc[-2]:
        sig.append(Signal("MACD", -1, "MACD below signal and falling"))
    else:
        sig.append(Signal("MACD", 0, "MACD momentum fading / flat"))

    # 4. RSI mean reversion
    rv = float(r.iloc[-1])
    if rv < 30:
        sig.append(Signal("RSI(14) reversion", 1, f"RSI {rv:.0f}: oversold"))
    elif rv > 70:
        sig.append(Signal("RSI(14) reversion", -1, f"RSI {rv:.0f}: overbought"))
    else:
        sig.append(Signal("RSI(14) reversion", 0, f"RSI {rv:.0f}: neutral"))

    # 5. Bollinger bands
    upper, lower = bb_mid.iloc[-1] + 2 * bb_sd.iloc[-1], bb_mid.iloc[-1] - 2 * bb_sd.iloc[-1]
    if last < lower:
        sig.append(Signal("Bollinger(20,2)", 1, "Closed below lower band: stretched to downside"))
    elif last > upper:
        sig.append(Signal("Bollinger(20,2)", -1, "Closed above upper band: stretched to upside"))
    else:
        pos = (last - lower) / (upper - lower) if upper > lower else 0.5
        sig.append(Signal("Bollinger(20,2)", 0, f"Inside bands ({pos:.0%} of range)"))

    # 6. Donchian 20-bar breakout
    if last > don_hi.iloc[-1]:
        sig.append(Signal("Breakout (20-bar)", 1, f"Broke above 20-bar high {don_hi.iloc[-1]:.5g}"))
    elif last < don_lo.iloc[-1]:
        sig.append(Signal("Breakout (20-bar)", -1, f"Broke below 20-bar low {don_lo.iloc[-1]:.5g}"))
    else:
        sig.append(Signal("Breakout (20-bar)", 0, f"Inside 20-bar range {don_lo.iloc[-1]:.5g}–{don_hi.iloc[-1]:.5g}"))

    score = sum(s.vote for s in sig)
    av = float(a.iloc[-1])
    highs, lows = swings(df)
    levels = {
        "resistance": sorted({round(x, 6) for x in highs if x > last})[:3],
        "support": sorted({round(x, 6) for x in lows if x < last}, reverse=True)[:3],
        "atr14": av,
    }

    def plan(direction):
        # stop: 1.5 ATR, pushed beyond the nearest swing level if that is within 3 ATR
        stop = last - direction * 1.5 * av
        ref = levels["support"] if direction > 0 else levels["resistance"]
        if ref and abs(last - ref[0]) <= 3 * av:
            stop = min(stop, ref[0] - 0.25 * av) if direction > 0 else max(stop, ref[0] + 0.25 * av)
        risk = abs(last - stop)
        t1 = last + direction * 2 * risk
        return {"entry": last, "stop_loss": stop, "target_1": t1,
                "target_2": last + direction * 3 * risk, "risk_per_unit": risk, "reward_risk_t1": 2.0}

    ind = {"rsi14": rv, "adx14": float(ad.iloc[-1]), "sma20": float(sma20.iloc[-1]),
           "sma50": float(sma50.iloc[-1]),
           "sma200": None if np.isnan(sma200.iloc[-1]) else float(sma200.iloc[-1]),
           "macd_hist": float(hist.iloc[-1]),
           "change_5_bars_pct": float((last / c.iloc[-6] - 1) * 100),
           "trend_strength": "strong" if ad.iloc[-1] > 25 else "weak/ranging"}
    return Report(ticker, timeframe, last, str(df.index[-1]), sig, score, ind, levels, plan(1), plan(-1))


def option_snapshot(underlying: str, right: str, strike: float, expiry: str) -> dict:
    """Contract data from Yahoo (US listed options): IV, bid/ask, volume, OI, days left."""
    import yfinance as yf
    tk = yf.Ticker(underlying)
    expiries = list(tk.options)
    if not expiries:
        return {"note": "No option chain available for this underlying on Yahoo."}
    exp = expiry if expiry in expiries else min(
        expiries, key=lambda e: abs((date.fromisoformat(e) - (date.fromisoformat(expiry) if expiry else date.today())).days))
    chain = tk.option_chain(exp)
    tbl = chain.calls if right == "call" else chain.puts
    row = tbl.iloc[(tbl.strike - strike).abs().argsort().iloc[0]]
    return {
        "expiry_used": exp, "requested_expiry": expiry or "not given (nearest used)",
        "days_to_expiry": (date.fromisoformat(exp) - date.today()).days,
        "strike": float(row.strike), "bid": float(row.bid), "ask": float(row.ask),
        "last": float(row.lastPrice), "implied_vol": float(row.impliedVolatility),
        "volume": int(row.volume) if not pd.isna(row.volume) else 0,
        "open_interest": int(row.openInterest) if not pd.isna(row.openInterest) else 0,
        "in_the_money": bool(row.inTheMoney),
    }


def run(inst, timeframe: str = "1D") -> Report:
    df = fetch(inst.yahoo, timeframe)
    rep = analyse(df, inst.yahoo, timeframe)
    if inst.asset_class == "option":
        try:
            rep.option = option_snapshot(inst.underlying, inst.right, inst.strike, inst.expiry)
        except Exception as e:
            rep.option = {"note": f"Option chain unavailable: {e}"}
    return rep
