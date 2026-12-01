"""The trader's profile: who they are, what they trade, their goals. Saved locally and fed to the AI
so every answer, suggestion and briefing is tailored to them.

Stored in %APPDATA%\\TradingAssistant\\profile.json (never uploaded anywhere except as context
in the AI requests the trader makes).
"""
from __future__ import annotations

import json
import os
import random
from datetime import date
from pathlib import Path

DIR = Path(os.environ.get("APPDATA", Path.home())) / "TradingAssistant"
FILE = DIR / "profile.json"

MARKETS = ["Stocks", "Forex", "Commodities", "Indices", "Futures", "Options", "Crypto", "Memecoins"]
SECTORS = ["Tech & AI", "Semiconductors", "Energy & oil", "Banks & finance", "Healthcare & biotech",
           "EVs & autos", "Defence", "Consumer & retail", "Mining & materials", "Real estate"]
STYLES = ["Scalping (minutes)", "Day trading", "Swing trading (days to weeks)",
          "Long-term investing", "A mix of everything"]
EXPERIENCE = ["Just starting out", "Some experience (1-2 years)", "Experienced (3+ years)"]
RISK = ["Careful: protect my capital first", "Balanced", "Aggressive: I chase big moves"]
SHORT_GOALS = ["Grow a small account steadily", "Make consistent weekly income",
               "Learn to read charts properly", "Catch big memecoin runs"]
LONG_GOALS = ["Build long-term wealth", "Trade full-time", "Beat the stock market", "Retire early"]

DEFAULTS = {"done": False, "name": "", "markets": [], "sectors": [], "style": "", "experience": "",
            "risk": "", "goal_short": "", "goal_long": "", "watchlist": [], "notes": [],
            "last_briefing": ""}


def load() -> dict:
    p = dict(DEFAULTS)
    try:
        p.update(json.loads(FILE.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    return p


def save(p: dict):
    DIR.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(p, indent=1), encoding="utf-8")


def parse_watchlist(text: str) -> list[str]:
    import re
    return [s.upper() for s in re.split(r"[,\s;/]+", text or "") if s.strip()][:15]


def add_note(p: dict, note: str) -> bool:
    note = " ".join(note.split())[:200]
    if not note or any(note.lower() == n.lower() for n in p["notes"]):
        return False
    p["notes"] = (p["notes"] + [note])[-25:]
    return True


def as_prompt(p: dict) -> str:
    """Profile text for the AI. Empty when the trader hasn't set one up."""
    rows = [("Name", p.get("name")), ("Markets they trade", ", ".join(p.get("markets") or [])),
            ("Favourite sectors", ", ".join(p.get("sectors") or [])), ("Style", p.get("style")),
            ("Experience", p.get("experience")), ("Risk appetite", p.get("risk")),
            ("Short-term goal", p.get("goal_short")), ("Long-term goal", p.get("goal_long")),
            ("Watchlist", ", ".join(p.get("watchlist") or []))]
    lines = [f"- {k}: {v}" for k, v in rows if v]
    lines += [f"- Note: {n}" for n in p.get("notes") or []]
    return "\n".join(lines)


def first_name(p: dict) -> str:
    return (p.get("name") or "").split(" ")[0].strip().title()


def initials(p: dict) -> str:
    parts = (p.get("name") or "").split()
    return "".join(w[0] for w in parts[:2]).upper()


def briefing_due(p: dict) -> bool:
    return p.get("last_briefing") != date.today().isoformat()


def mark_briefed(p: dict):
    p["last_briefing"] = date.today().isoformat()
    save(p)


IDEAS = {
    "Stocks": ["Which {sector} stocks are moving today, and why?",
               "Any big earnings this week I should know about?"],
    "Forex": ["What's driving the dollar this week, and which pairs look best?",
              "Which currency pairs have the cleanest setups right now?"],
    "Commodities": ["What's the outlook for gold and oil this week?",
                    "Is gold still a buy at these levels?"],
    "Indices": ["How are the major indices set up for today?",
                "Is the Nasdaq looking overbought right now?"],
    "Futures": ["What are the index futures pointing to for the next session?"],
    "Options": ["Any upcoming earnings that could make good options plays?",
                "Explain how I should size an options trade for my account"],
    "Crypto": ["How are Bitcoin and the big altcoins looking right now?",
               "What's the crypto market mood today?"],
    "Memecoins": ["Which memecoins are trending right now, and what are the risks?",
                  "How do I spot a memecoin rug pull before it happens?"],
}
GENERAL = ["What's hot in the markets right now?",
           "Give me a summary of today's economic and political news that could move prices",
           "What big events are coming up this week, and which markets could they hit?"]


def suggestions(p: dict, n: int = 3) -> list[str]:
    """Personal, rotating question ideas based on what the trader trades."""
    pool = []
    sector = random.choice(p.get("sectors") or ["tech"]).split(" &")[0].lower()
    for m in p.get("markets") or []:
        pool += [q.replace("{sector}", sector) for q in IDEAS.get(m, [])]
    for s in (p.get("watchlist") or [])[:4]:
        pool.append(f"How's {s} looking right now?")
    if p.get("goal_short"):
        pool.append("What should I focus on this week to reach my goal?")
    random.shuffle(pool)
    out = []
    if p.get("done") and briefing_due(p):
        out.append("☀  Give me my daily briefing")
    out.append("What's hot in the markets right now?")
    for q in pool + GENERAL:
        if len(out) >= n:
            break
        if q not in out:
            out.append(q)
    return out[:n]


def greeting_line(p: dict) -> str:
    """A short, varied question to open the chat with."""
    markets = p.get("markets") or []
    opts = ["What are we trading today?", "Ready to find some good setups?",
            "What's on your radar today?"]
    if "Memecoins" in markets:
        opts.append("Hunting for the next memecoin run today?")
    if "Forex" in markets:
        opts.append("Which pairs are we watching today?")
    if "Stocks" in markets:
        opts.append("Which stocks are on your list today?")
    if p.get("watchlist"):
        opts.append(f"Want a quick look at {random.choice(p['watchlist'])}?")
    return random.choice(opts)
