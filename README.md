# Trading Assistant (pop-up side panel for Windows)

A free AI advisor that pops up on the right side of your screen next to TradingView, Plus500, Axiom, etc.
It tells you whether it would enter a trade, when, and where to put the stop loss and targets.
**It never places trades.**

## Install

Download **TradingAssistant.zip**, extract it and double-click **Trading Assistant.exe**.
The first launch takes about 30 seconds. After that, new versions install from the **Update** button in the app.

## Publishing an update (for maintainers)

1. Change the code in `assistant/` and bump `APP_VERSION` in `assistant/version.py`.
2. `python build/make_release.py . specialk1974/trading-assistant "What's new"`
3. Commit and push `releases/` and `update.json` to `main`. Running apps pick it up within 6 hours or on restart.

## Free vs paid

| | Gemini (default) | Claude (optional) |
|---|---|---|
| Cost | Free | Pay per use, about a few cents per analysis. A Claude Pro/Max chat subscription does **not** include this; it needs a separate API key with credit at console.anthropic.com |
| News | Latest headlines from Google News + Yahoo Finance, fetched by the app | Claude searches the whole web itself, so news is deeper and fresher |
| Limits | Google's free daily limits (plenty for personal use). If you hit one, wait a minute or until tomorrow | Only your credit |
| Privacy | Google may use free-tier chats to improve its products. Don't type personal info | Not used for training |

You can switch any time in **Settings**.

## Using it

| Keys | What it does |
|---|---|
| **Ctrl+Alt+Space** | Pop the panel up, or hide it again |
| **Ctrl+Alt+A** | Analyse the chart in the window you're on |
| Enter / Shift+Enter | Send chat message / new line |

- It reads the window title to see what you're trading and its type: forex, commodities, futures, indices,
  shares, options (type e.g. `AAPL 190 C 2026-06-20`) and crypto.
- **Analyse** runs six strategies on free Yahoo Finance prices (trend, MA crossover, MACD, RSI, Bollinger,
  breakout), adds the news, and gives a verdict: ENTER LONG, ENTER SHORT, WAIT or AVOID, with entry, stop loss and targets.
- Ask anything in the chat box. It knows what's on your screen and remembers the last analysis.
- X only hides the panel. Use *Quit* to close it.

## Good to know

- In a browser, keep the chart tab active so the title shows the symbol.
- Prices come from Yahoo, which can differ slightly from Plus500/CFD prices; treat levels as zones.
- Option contract data only covers US-listed options.
- If the hotkeys don't work, use the buttons, or right-click the shortcut and *Run as administrator*.

Opinions only, not financial advice. Size positions so the stop loss risks only a small part of your account.
