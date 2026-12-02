"""Windows smoke test: drives the real app UI with a simulated AI and checks everything that can be
checked without the trader's API key. Writes results.txt and screenshots into OUT."""
import os, sys, time, json, traceback, tempfile, threading
OUT = os.environ["TA_OUT"]
RUN = os.environ.get("TA_RUN", "1")
os.makedirs(OUT, exist_ok=True)
data = tempfile.mkdtemp(prefix="ta_data_")
os.environ["APPDATA"] = data            # fresh settings + profile for every run
os.environ["GEMINI_API_KEY"] = "test-key"
results = []

def check(name, ok, detail=""):
    results.append(("PASS" if ok else "FAIL", name, str(detail)[:300]))

from PIL import ImageGrab
def shot(name):
    try:
        ImageGrab.grab(all_screens=True).save(os.path.join(OUT, f"run{RUN}_{name}.png"))
    except Exception as e:
        check(f"screenshot {name}", False, e)

from assistant import app, advisor, market, profile, capture, strategies, desktop, version
want = os.environ.get("TA_WANT", "2.0.1")
check(f"version is {want}", version.APP_VERSION == want, version.APP_VERSION)

# real free data on Windows (no key needed)
t0 = time.time()
try:
    snap = market.snapshot()
    check("market snapshot (Yahoo/CoinGecko/Google News)", "Biggest moves" in snap or "Headlines" in snap,
          f"{time.time()-t0:.1f}s, {len(snap)} chars: " + snap[:160].replace("\n", " | "))
except Exception as e:
    check("market snapshot", False, e)
try:
    from assistant import instrument
    rep = strategies.run(instrument.detect("XAUUSD"), "1D")
    check("strategies on XAUUSD 1D", rep.last_price > 0, f"price {rep.last_price:.2f}, score {rep.score:+d}")
except Exception as e:
    check("strategies on XAUUSD 1D", False, traceback.format_exc()[-300:])
try:
    wq = market.watchlist_quotes(["XAUUSD", "NAS100", "TSLA", "BTC"])
    check("watchlist quotes", wq.count("\n") >= 2, wq.replace("\n", " | "))
except Exception as e:
    check("watchlist quotes", False, e)

SEEN = {}
NG_PRICE = {}
class Fake:
    has_web_search = False
    def stream(self, system, msgs, on_text, fast=False, **k):
        last = msgs[-1]["content"]
        if system.startswith("You read trading screenshots"):
            SEEN["identify"] = last
            return json.dumps({"symbol": "Natural Gas", "asset_class": "commodity", "timeframe": "1h",
                               "price": NG_PRICE.get("p"), "platform": "Plus500", "other_instruments": ["Gold"]})
        SEEN["system"], SEEN["last"] = system, last
        time.sleep(0.8)
        if "PROFILE JUST SAVED" in last:
            r = "Welcome aboard, Sam! I'll tailor everything to your forex, stocks and memecoin trading.\n»»\nQ: What's hot in forex today?\nQ: How should I size my trades?"
        elif "DAILY BRIEFING" in last:
            r = "Morning Sam!\nMARKET MOOD\nRisk-on.\nYOUR MARKETS\n- Gold up\nON THE RADAR\n- CPI\nONE IDEA TO WATCH\nGold dip.\n»»\nQ: Show me the gold setup"
        elif "FULL ANALYSIS" in last:
            r = "XAUUSD | commodity | 1D\nVERDICT: ENTER LONG   Confidence: medium\n\nPLAN\nEntry: 2640\nStop loss: 2610\nTarget 1: 2700   Target 2: 2740\n»»\nQ: What would invalidate this?"
        else:
            r = "Here's what's moving: Bitcoin +4%, gold -1%.\n»»\nQ: Is Bitcoin a buy here?\nNOTE: Has a $2,000 account"
        for i in range(0, len(r), 8):
            on_text(r[i:i+8]); time.sleep(0.005)
        return r
advisor.make_provider = lambda cfg: Fake()

errors = []
p = app.Panel()
p.report_callback_exception = lambda *a: errors.append("".join(traceback.format_exception(*a)))
check("panel opens", True)

def chat_text():
    parts = []
    for kind, w in p._embeds:
        if kind == "card" and w.winfo_exists():
            parts.append(w.text_only())
    return "\n---\n".join(parts)

def wait_idle(then, timeout=40):
    start = time.time()
    def poll():
        if (not p.busy and not getattr(p, "_say_busy", False)) or time.time() - start > timeout:
            p.after(400, then)
        else:
            p.after(200, poll)
    p.after(300, poll)

steps = []
def step(f):
    steps.append(f); return f

@step
def s_intro():
    shot("01_start")
    check("onboarding intro shown", "get to know you" in chat_text(), chat_text()[:80])
    p._intro_choice("Let's do it")
@step
def s_name(): p._onb_answer("sam smith")
@step
def s_markets():
    shot("02_markets")
    p._onb_answer(["Forex", "Stocks", "Memecoins"])
@step
def s_sectors(): p._onb_answer(["Tech & AI"])
@step
def s_style(): p._onb_answer(profile.STYLES[2])
@step
def s_exp(): p._onb_answer(profile.EXPERIENCE[1])
@step
def s_risk(): p._onb_answer(profile.RISK[1])
@step
def s_gs(): p._onb_answer(profile.SHORT_GOALS[0])
@step
def s_gl(): p._onb_answer(profile.LONG_GOALS[1])
@step
def s_wl(): p._onb_answer("XAUUSD, NAS100, TSLA")
@step
def s_after_onb():
    shot("03_welcome")
    pr = profile.load()
    check("profile saved", pr["done"] and pr["name"] == "Sam Smith" and "Forex" in pr["markets"]
          and pr["watchlist"] == ["XAUUSD", "NAS100", "TSLA"], json.dumps(pr)[:200])
    check("AI welcome shown", "Welcome aboard" in chat_text())
    check("profile sent to AI", "ABOUT THIS TRADER" in SEEN.get("system", ""))
    check("trailer hidden from chat", "»»" not in chat_text() and "Q:" not in chat_text())
    p._ask_suggestion("What's hot in the markets right now?")
@step
def s_after_chat():
    shot("04_chat")
    check("chat reply shown", "Bitcoin +4%" in chat_text())
    check("snapshot attached to 'what's hot'", "MARKET SNAPSHOT" in SEEN.get("last", "") or "market data" in SEEN.get("last", ""))
    check("AI note remembered", "Has a $2,000 account" in profile.load()["notes"])
    labels = [getattr(w, "text", "") for w in p.chips.winfo_children()]
    check("follow-up bubbles shown", any("Bitcoin" in l for l in labels), labels)
    p.run_briefing()
@step
def s_after_brief():
    shot("05_briefing")
    check("briefing shown", "MARKET MOOD" in chat_text())
    check("briefing got live data", "DAILY BRIEFING REQUEST" in SEEN.get("last", ""), SEEN.get("last", "")[:200])
    p.symbol.set("XAUUSD")
    p.run_analysis()
@step
def s_natgas_scan():
    # trader has a gold position, the symbol box says gold and the window title says gold,
    # but the chart on screen is natural gas
    try:
        from assistant import instrument
        NG_PRICE["p"] = round(strategies.run(instrument.detect("NATGAS"), "1h").last_price, 3)
    except Exception:
        NG_PRICE["p"] = 3.2
    p.symbol.set("XAUUSD")
    p._last_title = "Gold | Plus500"
    from PIL import Image
    import io
    buf = io.BytesIO()
    Image.new("RGB", (400, 300), "#131722").save(buf, "JPEG")
    p._analyse_image(buf.getvalue())
@step
def s_natgas_check():
    shot("06b_natgas_scan")
    last = SEEN.get("last", "")
    check("scan reads the chart, not the gold position", "Instrument: NATGAS" in last, last[:120])
    check("strategies ran on natural gas", '"NG=F"' in last or "NATGAS" in last or "Natural gas" in last, "")
    check("gold marked as other instrument", "NOT the subject" in last and "Gold" in last, "")
    check("title passed only as a hint", "trust the chart itself" in SEEN.get("identify", ""), "")
    check("symbol box switched to natural gas", p.symbol.get() == "NATGAS", p.symbol.get())
    p.symbol.set("XAUUSD")
    p.run_analysis()
@step
def s_after_analysis():
    shot("06_analysis")
    check("analysis with real strategies", "ENTER LONG" in chat_text())
    # screen capture: a Notepad window should be found and grabbed
    import subprocess
    fake = ("import tkinter as tk; r=tk.Tk(); r.title('XAUUSD 3,690 ▲ Gold Spot / U.S. Dollar - TradingView'); "
            "r.geometry('900x600+500+100'); c=tk.Canvas(r,bg='#131722'); c.pack(fill='both',expand=1); "
            "[c.create_line(i*9,300-((i*37)%140),i*9+9,300-(((i+1)*37)%140),fill='#26a69a',width=2) for i in range(95)]; "
            "r.after(20000,r.destroy); r.mainloop()")
    np = subprocess.Popen([sys.executable, "-c", fake])
    time.sleep(4)
    try:
        rect, title = capture.find_window(["tradingview"])
        check("find_window finds a TradingView window", bool(rect), title)
        img = capture.grab(rect) if rect else None
        check("grab window screenshot", bool(img) and len(img) > 1000, f"{len(img or b'')} bytes")
        if img:
            open(os.path.join(OUT, f"run{RUN}_07_grab_window.png"), "wb").write(img)
        from assistant import instrument
        inst = instrument.detect(title) if title else None
        check("instrument detected from window title", bool(inst) and inst.symbol == "XAUUSD", inst and inst.symbol)
        top = capture.top_window()
        check("top_window", bool(top[0]), top[1])
        full = capture.grab_screen(capture.own_window_rect(p))
        check("live screen capture", bool(full) and len(full) > 1000, f"{len(full or b'')} bytes")
    except Exception:
        check("screen capture", False, traceback.format_exc()[-300:])
    np.kill()
    p.open_profile()
@step
def s_profile():
    shot("08_profile")
    for w in p.winfo_children():
        if w.winfo_class() == "Toplevel":
            w.destroy()
    p.new_chat()
@step
def s_newchat():
    shot("09_newchat")
    check("personal greeting after restart of chat", any(k == "hero" and "Sam" in w.title for k, w in p._embeds if w.winfo_exists()))
    p.live = False
    p.toggle_live()
    check("live screen toggles", p.live is True)
    p.toggle_live()
    p.geometry("380x700")
@step
def s_resize():
    shot("10_resized")
    check("no UI errors", not errors, "\n".join(errors)[-600:])
    p.destroy()

def run_steps(i=0):
    if i >= len(steps):
        return
    try:
        steps[i]()
    except Exception:
        check(f"step {steps[i].__name__}", False, traceback.format_exc()[-400:])
    if i + 1 < len(steps):
        wait_idle(lambda: run_steps(i + 1))

p.after(2500, run_steps)
p.after(240000, p.destroy)  # safety
try:
    p.mainloop()
except Exception:
    check("mainloop", False, traceback.format_exc()[-300:])

with open(os.path.join(OUT, f"results_run{RUN}.txt"), "w", encoding="utf-8") as f:
    for r in results:
        f.write(" | ".join(r) + "\n")
fails = [r for r in results if r[0] == "FAIL"]
print(f"run {RUN}: {len(results) - len(fails)} passed, {len(fails)} failed")
for r in results:
    print(" | ".join(r))
