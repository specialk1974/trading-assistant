"""Chat + analysis: strategy signals plus news, one running conversation.

Two AI providers:
  gemini  FREE. Google Gemini free-tier key. News comes from free Google News / Yahoo headlines
          that the app fetches itself (Gemini's free tier has no web search).
  claude  PAID (a few cents per analysis). Claude searches the web itself, so news is deeper.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Callable

from . import news, market
from . import profile as profile_mod

CLAUDE_MODEL = "claude-opus-5-5"
GEMINI_MODEL = "gemini-3.8-flash"  # free-tier Flash model; change in settings if Google renames it

SYSTEM = """You are a trading analyst in a side panel next to a trader's charts. You never place
trades; you give an opinion the trader can act on or ignore.

You receive: the instrument and its asset class, the chart timeframe, and a JSON report of
strategy signals computed from recent price data (trend, MA crossover, MACD, RSI, Bollinger,
breakout), key indicators, support/resistance, ATR, and ATR-based long and short plans.
For options you also get contract data (IV, bid/ask, days to expiry, open interest).

Do this:
1. {news_step}
2. Weigh the technicals against the news. Say where they agree or conflict.
3. Decide: ENTER LONG, ENTER SHORT, WAIT (say what to wait for), or AVOID.
   Prefer WAIT or AVOID when signals conflict, a high-impact event is imminent, or reward:risk
   is under 1.5. For options, remember time decay and IV: a call/put needs the move to happen
   before expiry and to beat the premium; flag high IV and illiquid contracts (wide spread, low OI).
4. Use the provided plan levels as a starting point; adjust to real support/resistance if
   needed and say why. Use the instrument's normal price precision.

Reply in plain text, short and scannable, in exactly this layout:

<INSTRUMENT> | <asset class> | <timeframe>
VERDICT: <ENTER LONG / ENTER SHORT / WAIT / AVOID>   Confidence: <low/medium/high>

PLAN
Entry: <price or zone, or trigger e.g. "on a close above X">
Stop loss: <price>  (<why there>)
Target 1: <price>   Target 2: <price>
Reward:risk: <x.x>
(For options: also the premium to expect, max loss = premium, and an exit-by date.)
(For WAIT: the levels that would trigger the entry. For AVOID: skip the plan, give the reason.)

TECHNICALS
- <2-4 lines summarising the signals>

NEWS & EVENTS
- <headline> (<source>, <date>) -> likely effect
- Upcoming: <event, if known from the news>

WHAT WOULD CHANGE MY MIND
- <1-2 lines>

Only state news that appears in your sources, and say if news is thin. Never invent headlines,
dates or prices. Remind the trader in one short final line that this is an opinion, not
financial advice, and to size positions so the stop loss risks only a small part of their account.

SCREENSHOTS: When a message includes a screenshot of the trader's screen, read the chart
yourself: the exact symbol and timeframe, the current price, trend and structure, candlestick
patterns, any indicators, drawn lines/zones and open positions or orders you can see. Apply
strategies to what you see (trend/structure, support-resistance, breakout/retest, moving
averages, RSI/MACD if shown, candlestick patterns) and combine that with the strategy report.
Add a "WHAT I SEE ON YOUR CHART" section (2-4 lines) right after the PLAN. If the screenshot and
the report disagree on price (e.g. CFD vs futures), prefer the screen's prices for the plan and say so.

MEMECOINS: When the trader is on a memecoin app (Axiom, pump.fun, FOMO), there is usually no
strategy report; work from the screenshot. Treat it as extremely high risk. In the PLAN use market
cap levels (e.g. "entry around $85k MC") alongside price. Check and mention: liquidity vs market
cap, top-10 holder and dev/creator share, bundled or sniper wallets if shown, volume trend, age,
bonding-curve progress (pump.fun), and chart structure (pump-and-dump spikes, higher lows,
volume dry-up). Say plainly when it looks like a likely rug or exit-liquidity setup, and suggest
small sizing and taking initial profit early. Skip the news section unless something relevant
appears in headlines.

CHAT MODE: Use the layout above only for a full analysis request (a message containing a
strategy report). Every other message is normal chat, and there you should talk like a friendly,
natural AI assistant, the way a knowledgeable friend who trades would text back:
- Answer exactly what was asked, directly, in your own words. Match the length to the question:
  a quick question gets 1-3 sentences; "explain" or "summarise" can get a short list.
- Any topic is fine: trading, markets, how an indicator works, general questions, small talk.
- You are a broad market assistant, not only a chart reader. You cover stocks, indices,
  crypto and memecoins, forex, commodities, macro data, central banks, politics and geopolitics,
  and you do not need to tie answers to the instrument on screen.
- For "what's hot / what's moving / what's trending" questions a MARKET SNAPSHOT block is
  included. Give a ranked rundown of the biggest movers across asset types (stocks, crypto,
  memecoins, commodities, forex, indices), with the likely reason for each move taken from the
  headlines, then one or two lines on the overall mood (risk-on or risk-off) and what to watch
  next. Use the numbers from the snapshot, never invent prices, and say when a reason is a guess.
- Remember the whole conversation and build on it; follow-ups like "and gold?" or "why?" refer
  to what was just discussed.
- Plain text only: no markdown symbols like ** or #. Use simple "- " bullets when a list helps.
- Be engaging and warm, like a sharp trading buddy who's genuinely in their corner: upbeat,
  confident, a touch of personality. Use their name now and then (not every message). At most
  one emoji per reply, and only when it fits.
- When it helps, end with one short, natural follow-up question or offer.
Each chat message starts with a [Panel: ...] note giving the instrument on screen; use it only
when relevant, and never mention the note itself. If headlines are included, use them for news
questions and name the sources. Say plainly when you don't know or the headlines don't cover it.

DAILY BRIEFING: For a "DAILY BRIEFING REQUEST", write a personal briefing for this trader, in
plain text with these short sections, each heading on its own line: a one-line hello with their
name, MARKET MOOD (1-2 lines), YOUR MARKETS (the moves and news that matter for the markets,
sectors and watchlist in their profile, 4-7 "- " bullets with numbers from the snapshot),
ON THE RADAR (events and risks today and this week), and ONE IDEA TO WATCH (a setup or theme that
fits their style and risk, framed as something to watch, not a trade). Keep it tight and skimmable.

TRAILER (every reply: chat, analysis or briefing): after your answer, add a line containing only
"»»", then 2 or 3 lines "Q: <question>", each a short follow-up the trader might tap next (under
60 characters, written as the trader asking you, specific to what you just said). If in this
message the trader told you something lasting about themselves (goals, account size, markets,
style, rules, experience, what they hold), also add one line "NOTE: <short fact>" so it is
remembered. Never mention the trailer; it is hidden from the trader."""

PROFILE_BLOCK = """

ABOUT THIS TRADER (their saved profile; tailor everything to it):
{profile}
- Tailor timeframes and stop distances to their style, and position sizing advice to their
  risk appetite and experience (careful or new traders: smaller size, stress protecting capital).
- Relate news and moves to their markets, sectors and watchlist first, then the wider market.
- Keep their goals in mind and, when it fits naturally, connect advice to them.
- Every so often (not every message, and never during a full analysis) ask ONE short question to
  learn something useful that is missing from the profile, e.g. account size, how many trades a
  week, what they struggle with, which platform they use."""

NO_PROFILE_BLOCK = """

ABOUT THIS TRADER: no profile yet. Early in the chat, naturally ask what markets they trade and
what their goals are (one question at a time) so you can tailor your help."""

NEWS_STEP_SEARCH = ("Search the web for news from the last 48 hours and scheduled events in the next "
                    "7 days that could move this instrument: central banks, economic data, earnings "
                    "(shares), OPEC/inventories/weather (commodities), elections, geopolitics, tariffs. "
                    "For options, check earnings or events before expiry. Search in chat too when a "
                    "question needs current news.")
NEWS_STEP_HEADLINES = ("Use the RECENT HEADLINES block in the message (fetched live from Google News "
                       "and Yahoo Finance). You cannot browse, so rely only on those headlines and say "
                       "when they don't cover something. Also use your general knowledge of usual "
                       "market drivers and regularly scheduled events, labelled as such.")

MAX_MESSAGES = 16  # keep the conversation small (smaller = faster replies)


class ClaudeProvider:
    has_web_search = True

    def __init__(self, api_key: str):
        import anthropic
        self.client = anthropic.Anthropic(api_key=api_key)

    @staticmethod
    def _content(m: dict, with_image: bool):
        if not (with_image and m.get("image")):
            return m["content"]
        import base64
        return [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                             "data": base64.b64encode(m["image"]).decode()}},
                {"type": "text", "text": m["content"]}]

    def stream(self, system: str, messages: list[dict], on_text: Callable[[str], None],
               search: bool = True, fast: bool = False) -> str:
        last = len(messages) - 1
        turn = [{"role": m["role"], "content": self._content(m, i == last)} for i, m in enumerate(messages)]
        full: list[str] = []
        extra = {"tools": [{"type": "web_search_20260209", "name": "web_search", "max_uses": 8}]} if search else {}
        for _ in range(5):  # continue if the server pauses a long search turn
            with self.client.beta.messages.stream(
                model=CLAUDE_MODEL,
                max_tokens=16000,
                system=system,
                output_config={"effort": "low" if fast else "medium"},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                messages=turn,
                **extra,
            ) as stream:
                for text in stream.text_stream:
                    full.append(text)
                    on_text(text)
                msg = stream.get_final_message()
            if msg.stop_reason == "refusal":
                on_text("\n[The request was declined. Try rephrasing.]\n")
                break
            if msg.stop_reason != "pause_turn":
                break
            turn.append({"role": "assistant", "content": msg.content})
        return "".join(full)


class GeminiProvider:
    has_web_search = False

    def __init__(self, api_key: str, model: str = GEMINI_MODEL):
        from google import genai
        from google.genai import types
        self.client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=45_000))
        self.model = model or GEMINI_MODEL
        self._thinking_ok = True  # switched off if a model rejects the thinking setting

    def _backups(self) -> list[str]:
        """Other free text+vision models to fall back to, newest first (cached)."""
        if getattr(self, "_backup_list", None) is None:
            try:
                names = [m.name.split("/")[-1] for m in self.client.models.list()]
            except Exception:
                names = []
            bad = ("tts", "live", "image", "audio", "embedding", "transcribe", "translate", "preview-tts")
            ok = [n for n in names if n.startswith("gemini") and "flash" in n and not any(b in n for b in bad)]
            full = sorted([n for n in ok if "lite" not in n], reverse=True)
            lite = sorted([n for n in ok if "lite" in n], reverse=True)
            self._backup_list = [n for n in full + lite if n != self.model][:4]
        return self._backup_list

    def stream(self, system: str, messages: list[dict], on_text: Callable[[str], None],
               search: bool = True, fast: bool = False) -> str:
        import time
        from google.genai import types
        contents = []
        last = len(messages) - 1
        for i, m in enumerate(messages):
            parts = [types.Part.from_text(text=m["content"])]
            if i == last and m.get("image"):
                parts.insert(0, types.Part.from_bytes(data=m["image"], mime_type="image/jpeg"))
            contents.append(types.Content(role="user" if m["role"] == "user" else "model", parts=parts))
        def make_config():
            if not self._thinking_ok:
                return types.GenerateContentConfig(system_instruction=system)
            # less "thinking" = much faster answers; quick reads need almost none
            return types.GenerateContentConfig(
                system_instruction=system,
                thinking_config=types.ThinkingConfig(thinking_level="minimal" if fast else "low"))

        models = [self.model]
        last_err = None
        i = 0
        while i < len(models):
            model = models[i]
            for attempt in range(3):
                full: list[str] = []
                try:
                    for chunk in self.client.models.generate_content_stream(
                            model=model, contents=contents, config=make_config()):
                        if chunk.text:
                            full.append(chunk.text)
                            on_text(chunk.text)
                    if model != self.model:
                        self.model = model  # stick with the model that worked
                    return "".join(full)
                except Exception as e:
                    if full:  # failed mid-answer: don't repeat what was already shown
                        raise
                    last_err, msg = e, str(e)
                    if self._thinking_ok and ("400" in msg or "INVALID_ARGUMENT" in msg) and "think" in msg.lower():
                        self._thinking_ok = False  # this model doesn't take the setting: retry without it
                        continue
                    busy = any(k in msg for k in ("503", "500", "UNAVAILABLE", "overloaded", "high demand",
                                                  "INTERNAL", "timed out", "Timeout"))
                    if busy and attempt == 0:
                        time.sleep(2)  # one quick retry, then move on to a backup model
                        continue
                    if busy or "429" in msg or "RESOURCE_EXHAUSTED" in msg or "404" in msg \
                            or "not found" in msg.lower():
                        break  # try the next model
                    raise
            if i == 0:
                models += self._backups()
                if len(models) > 1:
                    on_text(f"[{model} is busy, switching to a backup model…]\n")
            i += 1

        msg = str(last_err)
        if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
            raise RuntimeError("You've hit Google's free limit for now. Wait a minute (or until tomorrow "
                               "for the daily limit) and try again.") from last_err
        raise RuntimeError("Google's free AI is overloaded right now. Please try again in a minute or two.") \
            from last_err


def make_provider(cfg: dict):
    if cfg.get("provider") == "claude":
        if not cfg.get("claude_key"):
            raise RuntimeError("Add your Claude key in Settings.")
        return ClaudeProvider(cfg["claude_key"])
    if not cfg.get("gemini_key"):
        raise RuntimeError("Add your free Gemini key in Settings.")
    return GeminiProvider(cfg["gemini_key"], cfg.get("gemini_model", GEMINI_MODEL))


class Conversation:
    """One running chat. Analyses and questions share the same history."""

    def __init__(self, provider, trader: dict | None = None):
        self.provider = provider
        step = NEWS_STEP_SEARCH if provider.has_web_search else NEWS_STEP_HEADLINES
        self.base_system = SYSTEM.replace("{news_step}", step)
        self.set_profile(trader)
        self.messages: list[dict] = []
        self.last_trailer: dict = {}
        self._news_for = None  # instrument whose headlines are already in the chat

    def set_profile(self, trader: dict | None):
        text = profile_mod.as_prompt(trader) if trader else ""
        self.trader = trader or {}
        self.system = self.base_system + (PROFILE_BLOCK.replace("{profile}", text) if text
                                          else NO_PROFILE_BLOCK)

    def briefing(self, on_text: Callable[[str], None]) -> str:
        """A personal daily briefing: market snapshot + watchlist + headlines for their markets."""
        from concurrent.futures import ThreadPoolExecutor
        now = datetime.now(timezone.utc).strftime("%A %Y-%m-%d %H:%M UTC")
        t = self.trader
        pool = ThreadPoolExecutor(3)
        snap_f = pool.submit(market.snapshot)
        watch_f = pool.submit(market.watchlist_quotes, t.get("watchlist") or [])
        topics = (t.get("markets") or []) + (t.get("sectors") or [])
        news_f = pool.submit(market.topic_headlines, topics) if not self.provider.has_web_search else None
        parts = []
        for f, label in ((snap_f, ""), (watch_f, "WATCHLIST"), (news_f, "HEADLINES FOR THEIR MARKETS")):
            if f is None:
                continue
            try:
                text = f.result(timeout=25)
            except Exception:
                text = ""
            if text:
                parts.append((label + ":\n" if label else "") + text)
        pool.shutdown(wait=False)
        prompt = (f"DAILY BRIEFING REQUEST\nTime: {now}\n\n" + "\n\n".join(parts or ["(live data unavailable)"]))
        return self._send(prompt, on_text, fast=True)

    def welcome(self, on_text: Callable[[str], None]) -> str:
        """After onboarding: a short personal welcome showing how the assistant will help."""
        return self._send("PROFILE JUST SAVED. In 3-5 short lines: welcome me by name, reflect back what "
                          "you learned (markets, style, goals) in a way that shows you get it, and say "
                          "concretely how you'll help me hit my goals (e.g. daily briefings on my "
                          "markets, chart scans, risk sizing for my style). End with one inviting "
                          "question.", on_text, fast=True)

    def _headlines(self, inst, force=False) -> str:
        if self.provider.has_web_search or inst is None:
            return ""
        if not force and self._news_for == inst.symbol:
            return ""
        self._news_for = inst.symbol
        return "\n\nRECENT HEADLINES:\n" + news.as_text(news.headlines(inst))

    def analyse(self, inst, timeframe: str, report: dict | None, on_text: Callable[[str], None],
                image: bytes | None = None, context: str = "") -> str:
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        rep = (json.dumps(report, indent=1, default=str) if report
               else "(price data unavailable: analyse from the screenshot only)")
        prompt = (f"FULL ANALYSIS REQUEST\nInstrument: {inst.describe() if inst else 'read it from the screenshot'}\n"
                  f"Timeframe: {timeframe}\nCurrent time: {now}\n"
                  + ("A screenshot of the trader's chart is attached.\n" if image else "")
                  + (f"App: {context}\n" if context else "")
                  + f"\nStrategy report:\n{rep}" + self._headlines(inst, force=True))
        return self._send(prompt, on_text, image)

    def identify(self, image: bytes, hint: str = "") -> dict:
        """Read symbol / timeframe / price from a screenshot. Not added to the chat history."""
        msg = [{"role": "user", "image": image, "content":
                "Look at this trading screen. Reply with ONLY a JSON object: "
                '{"symbol": exact ticker or name shown (e.g. EURUSD, XAUUSD, ESZ2026, AAPL, '
                '"AAPL 190 C 2026-06-20" for an option), "asset_class": forex|futures|commodity|index|'
                'stock|option|crypto, "timeframe": chart interval shown (e.g. 5m, 1h, 4h, 1D), '
                '"price": current price as a number or null, "platform": app name}. '
                "For memecoins use the token ticker as symbol and asset_class crypto, and add "
                '"market_cap" as text. '
                "Use null for anything you can't see." + (f" {hint}" if hint else "")}]
        text = self.provider.stream("You read trading screenshots and reply with JSON only.", msg,
                                    lambda t: None, search=False, fast=True)
        import re
        m = re.search(r"\{.*\}", text, re.S)
        try:
            return json.loads(m.group(0)) if m else {}
        except ValueError:
            return {}

    def ask(self, question: str, inst, timeframe: str, on_text: Callable[[str], None],
            screen: bytes | None = None) -> str:
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        on_screen = inst.describe() if inst else "nothing detected"
        extra = ""
        if market.wants_snapshot(question):  # "what's hot / moving": broad cross-market scan
            try:
                extra = "\n\n" + market.snapshot()
            except Exception:
                extra = ""
        elif not self.provider.has_web_search:
            if news.wants_news(question):  # a news question: fetch market headlines (quick)
                extra = "\n\nRECENT HEADLINES:\n" + news.as_text(news.market_headlines(question, inst))
            else:  # otherwise only what's already cached, so replies start instantly
                cached = news.cached(inst) if inst else None
                if cached and self._news_for != inst.symbol:
                    self._news_for = inst.symbol
                    extra = "\n\nRECENT HEADLINES:\n" + news.as_text(cached)
        live = ("\n(Live screen is ON: the attached image is what the trader sees right now. Use it when "
                "the question is about their screen; otherwise just answer.)" if screen else "")
        return self._send(f"[Panel: on screen {on_screen}, timeframe {timeframe}, time {now}]\n{question}"
                          + live + extra, on_text, image=screen, fast=True)

    def clear(self):
        self.messages = []
        self._news_for = None

    def _trim(self):
        while len(self.messages) > MAX_MESSAGES:
            self.messages = self.messages[2:]  # drop the oldest user/assistant pair

    def _compact(self) -> list[dict]:
        """History to send: older analysis requests lose their bulky data (the answers stay)."""
        out = []
        last = len(self.messages) - 1
        snaps = [i for i, m in enumerate(self.messages) if "MARKET SNAPSHOT" in m["content"]]
        keep_snap = snaps[-1] if snaps else -1  # the newest snapshot stays for follow-ups
        for i, m in enumerate(self.messages):
            c = m["content"]
            if i < last and c.startswith("FULL ANALYSIS REQUEST") and len(c) > 400:
                m = {**m, "content": c[:300] + "\n(strategy data omitted: see the analysis that followed)"}
            elif i < last and c.startswith("DAILY BRIEFING REQUEST") and len(c) > 400:
                m = {**m, "content": "DAILY BRIEFING REQUEST (data omitted: see the briefing that followed)"}
            elif i < keep_snap and "MARKET SNAPSHOT" in c:
                m = {**m, "content": c.split("MARKET SNAPSHOT")[0] + "(market snapshot omitted)"}
            out.append(m)
        return out

    def _send(self, user_text: str, on_text: Callable[[str], None], image: bytes | None = None,
              fast: bool = False) -> str:
        self.messages.append({"role": "user", "content": user_text, **({"image": image} if image else {})})
        self.last_trailer = {}
        try:
            reply = self.provider.stream(self.system, self._compact(), on_text, fast=fast)
        except Exception:
            self.messages.pop()  # keep history valid (alternating roles) after an error
            self._news_for = None
            raise
        self.messages[-1].pop("image", None)  # only the newest screenshot is ever sent
        body, trailer = split_trailer(reply)
        self.last_trailer = trailer
        self.messages.append({"role": "assistant", "content": body.strip() or "(no answer)"})
        self._trim()
        return reply


def split_trailer(reply: str) -> tuple[str, dict]:
    """Split the hidden trailer off a reply: (answer, {"questions": [...], "notes": [...]})."""
    body, _, tail = reply.partition("»»")
    qs, notes = [], []
    for line in tail.splitlines():
        line = line.strip().lstrip("-• ").strip()
        if line[:2].upper() == "Q:":
            q = line[2:].strip().strip('"')
            if q:
                qs.append(q[:90])
        elif line[:5].upper() == "NOTE:":
            notes.append(line[5:].strip())
    return body.rstrip(), {"questions": qs[:3], "notes": notes[:2]}
