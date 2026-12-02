"""Pop-up side panel with a chat. Docked to the right edge, always on top.

Ctrl+Alt+Space  show / hide the panel
Ctrl+Alt+A      analyse what's in the active window (and show the panel)
Ctrl+Alt+S      screenshot the active window and analyse the chart on it

Advisor only. It never places trades.
"""
from __future__ import annotations

import os
import queue
import threading
import tkinter as tk
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText

from . import advisor, apps, capture, desktop, instrument, news, settings, strategies, ui, updater
from . import profile, profile_ui
from .version import APP_VERSION

TITLE = "Trading Assistant"
WIDTH = 460
HOTKEY_TOGGLE = "ctrl+alt+space"
HOTKEY_ANALYSE = "ctrl+alt+a"
HOTKEY_SCAN = "ctrl+alt+s"
FONT = "Segoe UI"
C = {  # dark theme
    "bg": "#0a0e16", "card": "#121a29", "field": "#1a2335", "line": "#26314a", "text": "#e8ecf4",
    "muted": "#8892a8", "accent": "#4f7cff", "accent_hi": "#7aa2ff", "accent_bg": "#1d2b5e",
    "you": "#2a3b66", "chip": "#121a2a", "green": "#22c55e", "red": "#ef4444", "amber": "#f59e0b",
    "ai": "#121a29", "ai_border": "#212c45", "violet": "#8b5cf6",
}
GRAD_USER = ["#3b6cf6", "#6d4aff"]           # trader's bubbles
GRAD_HERO = ["#1f3fa8", "#5326b0", "#0d7a86"]  # greeting banner
GRAD_HEAD = ["#0f1a35", "#1b1446", "#0a2733"]  # header bar
GRAD_AI = ["#0ea5e9", "#7c3aed"]              # AI avatar
GRAD_ME = ["#f59e0b", "#ec4899"]              # trader avatar
BADGE = {"forex": "#3b82f6", "commodity": "#d97706", "futures": "#8b5cf6", "index": "#0ea5e9",
         "stock": "#10b981", "option": "#ec4899", "crypto": "#f59e0b"}


class Panel(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(TITLE)
        icon = desktop.make_icon()
        if icon:
            try:
                self.iconbitmap(default=str(icon))  # window + taskbar icon
            except tk.TclError:
                pass
        self.attributes("-topmost", True)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{WIDTH}x{sh - 80}+{sw - WIDTH - 10}+0")
        self.minsize(380, 500)
        self.protocol("WM_DELETE_WINDOW", self.hide)  # X hides; use Quit to exit
        self.q: queue.Queue = queue.Queue()
        self.busy = False
        self.visible = True
        self._last_title = ""
        self._last_rect = None  # last trading window seen, for the Scan button
        self.convo: advisor.Conversation | None = None
        self.cfg = settings.load()
        self.prof = profile.load()
        self._card = None          # AI card currently being written
        self._in_trailer = False   # hide the reply's follow-up/notes trailer while streaming
        self._pend = ""
        self._typing_card = None
        self._embeds = []          # (kind, widget) of resizable things in the chat
        self.onb = None            # onboarding state while getting to know the trader

        self.symbol = tk.StringVar()
        self.kind = tk.StringVar(value="—")
        self.timeframe = tk.StringVar(value="1D")
        self.auto = tk.BooleanVar(value=True)
        self.status = tk.StringVar(value="Watching the active window…")
        self.live = bool(self.cfg.get("live_screen", False))
        self.app_name = tk.StringVar(value=self.cfg.get("trading_app", apps.AUTO))
        if self.app_name.get() not in apps.NAMES:
            self.app_name.set(apps.AUTO)
        self._build()
        self.symbol.trace_add("write", lambda *_: self._update_kind())
        self.after(1000, self._poll_window)
        self.after(50, self._drain)
        self._register_hotkeys()
        self._greet()
        self._update = None
        if not settings.is_ready(self.cfg):
            self.after(300, self.open_settings)
        self.after(3000, self.check_updates)
        threading.Thread(target=desktop.ensure_shortcuts, daemon=True).start()

    # ---------- layout ----------
    def _style(self):
        self.configure(bg=C["bg"])
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure(".", background=C["bg"], foreground=C["text"], fieldbackground=C["field"],
                     bordercolor=C["line"], lightcolor=C["card"], darkcolor=C["card"],
                     troughcolor=C["bg"], font=(FONT, 10))
        st.configure("TFrame", background=C["bg"])
        st.configure("Card.TFrame", background=C["card"])
        st.configure("TLabel", background=C["bg"], foreground=C["text"])
        st.configure("Card.TLabel", background=C["card"])
        st.configure("Muted.TLabel", background=C["card"], foreground=C["muted"], font=(FONT, 9))
        st.configure("TLabelframe", background=C["card"], bordercolor=C["line"])
        st.configure("TLabelframe.Label", background=C["card"], foreground=C["muted"])
        st.configure("TButton", background=C["field"], foreground=C["text"], borderwidth=0, padding=(10, 5))
        st.map("TButton", background=[("active", C["line"]), ("disabled", C["card"])],
               foreground=[("disabled", C["muted"])])
        st.configure("TEntry", fieldbackground=C["field"], foreground=C["text"], insertcolor=C["text"],
                     borderwidth=0, padding=6)
        st.configure("TRadiobutton", background=C["card"], foreground=C["text"])
        st.configure("TCheckbutton", background=C["card"], foreground=C["muted"])
        st.map("TRadiobutton", background=[("active", C["card"])])
        st.map("TCheckbutton", background=[("active", C["card"])])
        st.configure("Vertical.TScrollbar", background=C["field"], troughcolor=C["card"], arrowcolor=C["muted"],
                     borderwidth=0, gripcount=0)
        st.map("Vertical.TScrollbar", background=[("active", C["line"])])

    def _btn(self, parent, text, cmd, kind="ghost", **kw):
        colors = {"primary": (C["accent"], "#ffffff", C["accent_hi"]),
                  "ghost": (C["field"], C["text"], C["line"]),
                  "link": (C["bg"], C["muted"], C["bg"])}[kind]
        b = tk.Button(parent, text=text, command=cmd, bg=colors[0], fg=colors[1], activebackground=colors[2],
                      activeforeground=colors[1], relief="flat", bd=0, cursor="hand2", highlightthickness=0,
                      font=(FONT, 10, "bold" if kind == "primary" else "normal"),
                      padx=12 if kind != "link" else 6, pady=6 if kind != "link" else 2,
                      disabledforeground=C["muted"], **kw)
        b.bind("<Enter>", lambda e: b.config(bg=colors[2]) if str(b["state"]) == "normal" else None)
        b.bind("<Leave>", lambda e: b.config(bg=colors[0]))
        return b

    def _build(self):
        self._style()
        # header: gradient bar with logo, live dot, the trader's avatar and window buttons
        logo = desktop.logo_png(26)
        self._logo = None
        if logo:
            try:
                self._logo = tk.PhotoImage(file=str(logo))
            except tk.TclError:
                self._logo = None
        self.head = tk.Canvas(self, bg=C["bg"], height=60, highlightthickness=0, bd=0)
        self.head.pack(fill="x")
        self.head.bind("<Configure>", lambda e: self._draw_header())
        self._pulse_on = True
        self.after(700, self._pulse)

        # update banner (shown when a new version exists)
        self.update_bar = tk.Frame(self, bg=C["accent_bg"])
        self.update_msg = tk.Label(self.update_bar, text="", bg=C["accent_bg"], fg=C["text"], font=(FONT, 9),
                                   justify="left", wraplength=WIDTH - 140)
        self.update_msg.pack(side="left", padx=10, pady=8)
        self.update_btn = self._btn(self.update_bar, "Update", self.install_update, "primary")
        self.update_btn.pack(side="right", padx=8, pady=6)

        # instrument card
        card = tk.Frame(self, bg=C["card"], highlightthickness=0)
        card.pack(fill="x", padx=12, pady=4)
        self._card = card
        row = tk.Frame(card, bg=C["card"])
        row.pack(fill="x", padx=12, pady=(10, 2))
        tk.Entry(row, textvariable=self.symbol, bg=C["card"], fg=C["text"], insertbackground=C["text"],
                 relief="flat", font=(FONT, 18, "bold"), width=14, highlightthickness=0).pack(side="left")
        self._ph = tk.Label(row, text="Type a symbol, or scan your chart", bg=C["card"], fg=C["muted"],
                            font=(FONT, 11), cursor="xterm")
        self._ph.bind("<Button-1>", lambda e: row.winfo_children()[0].focus_set())
        self.symbol.trace_add("write", lambda *_: self._paint_placeholder())
        self.after(50, self._paint_placeholder)
        self.badge = tk.Label(row, textvariable=self.kind, bg=C["line"], fg=C["text"], font=(FONT, 8, "bold"),
                              padx=8, pady=2)
        self.badge.pack(side="right")
        tf = tk.Frame(card, bg=C["card"])
        tf.pack(fill="x", padx=12, pady=(6, 4))
        self.tf_buttons = {}
        for t in strategies.TIMEFRAMES:
            b = tk.Button(tf, text=t, relief="flat", bd=0, cursor="hand2", highlightthickness=0, font=(FONT, 9, "bold"), padx=10, pady=3,
                          command=lambda t=t: self.timeframe.set(t))
            b.pack(side="left", padx=(0, 4))
            self.tf_buttons[t] = b
        self.timeframe.trace_add("write", lambda *_: self._paint_timeframes())
        self._paint_timeframes()
        ttk.Checkbutton(tf, text="Auto-detect", variable=self.auto).pack(side="right")
        approw = tk.Frame(card, bg=C["card"])
        approw.pack(fill="x", padx=12, pady=(2, 4))
        tk.Label(approw, text="App", bg=C["card"], fg=C["muted"], font=(FONT, 9)).pack(side="left")
        om = tk.OptionMenu(approw, self.app_name, *apps.NAMES, command=lambda _: self._app_changed())
        om.config(bg=C["field"], fg=C["text"], activebackground=C["line"], activeforeground=C["text"],
                  relief="flat", bd=0, highlightthickness=0, font=(FONT, 9, "bold"), padx=10, pady=3,
                  cursor="hand2", width=12, anchor="w")
        om["menu"].config(bg=C["field"], fg=C["text"], activebackground=C["accent"], activeforeground="#fff",
                          bd=0, font=(FONT, 10))
        om.pack(side="left", padx=(8, 0))
        ttk.Label(card, textvariable=self.status, style="Muted.TLabel", wraplength=WIDTH - 50).pack(
            anchor="w", padx=12, pady=(0, 10))

        # actions
        bar = tk.Frame(self, bg=C["bg"])
        bar.pack(fill="x", padx=12, pady=8)
        self.scan_btn = self._btn(bar, "◉  Scan chart", self.scan_screen, "primary")
        self.scan_btn.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.analyse_btn = self._btn(bar, "Analyse", self.run_analysis)
        self.analyse_btn.pack(side="left", padx=(0, 6))
        self.brief_btn = self._btn(bar, "☀ Briefing", self.run_briefing)
        self.brief_btn.pack(side="left", padx=(0, 6))
        self._btn(bar, "↺ New", self.new_chat).pack(side="left")

        # live screen switch
        live = tk.Frame(self, bg=C["bg"])
        live.pack(fill="x", padx=12, pady=(0, 4))
        self.live_btn = tk.Label(live, text="", bg=C["bg"], font=(FONT, 9, "bold"), cursor="hand2", padx=2)
        self.live_btn.pack(side="left")
        self.live_btn.bind("<Button-1>", lambda e: self.toggle_live())
        self.live_note = tk.Label(live, text="", bg=C["bg"], fg=C["muted"], font=(FONT, 8))
        self.live_note.pack(side="left", padx=6)
        self._paint_live()

        # chat
        wrap = tk.Frame(self, bg=C["bg"], highlightthickness=0)
        self._chat_wrap = wrap
        sb = ttk.Scrollbar(wrap, orient="vertical")
        sb.pack(side="right", fill="y")
        self.out = tk.Text(wrap, wrap="word", font=(FONT, 10), state="disabled", bg=C["bg"], fg=C["text"],
                           relief="flat", padx=12, pady=10, yscrollcommand=lambda a, b: self._autoscrollbar(sb, a, b), cursor="arrow",
                           selectbackground=C["accent"], spacing3=2, highlightthickness=0)
        self.out.pack(fill="both", expand=True)
        sb.config(command=self.out.yview)
        self._style_text(self.out)
        self.out.bind("<Configure>", lambda e: self._on_chat_resize())

        # suggested questions (shown on a fresh chat)
        self.chips = tk.Frame(self, bg=C["bg"])

        # input
        box = ui.RoundBox(self, bg=C["bg"], fill=C["field"], border=C["line"], focus_border=C["accent"])
        footer = tk.Label(self, text="Ctrl+Alt+S scan  ·  Ctrl+Alt+A analyse  ·  Ctrl+Alt+Space show/hide\n"
                                     f"Opinions only, not financial advice. Never places trades.  ·  v{APP_VERSION}",
                          bg=C["bg"], fg=C["muted"], font=(FONT, 8), justify="center")
        footer.pack(side="bottom", pady=(2, 8))
        box.pack(side="bottom", fill="x", padx=12, pady=(8, 4))
        self._input_box = box
        self.send_btn = ui.RoundButton(box, "↑", self.send_chat, bg=C["field"], fill=C["accent"],
                                       hover=C["accent_hi"], fg="#ffffff", font=(FONT, 13, "bold"))
        self.entry = tk.Text(box, height=2, wrap="word", font=(FONT, 10), bg=C["field"], fg=C["text"],
                             insertbackground=C["text"], relief="flat", padx=4, pady=4, highlightthickness=0)
        box.host(self.entry, right=self.send_btn)
        self.entry.bind("<Return>", self._on_enter)
        self.entry.bind("<FocusIn>", lambda e: box.set_focus(True))
        self.entry.bind("<FocusOut>", lambda e: box.set_focus(False))

        self._chat_wrap.pack(fill="both", expand=True, padx=12, pady=4)  # packed last: takes the leftover space

    # ---------- updates ----------
    def check_updates(self):
        def work():
            try:
                self.q.put(("update", updater.check(self.cfg.get("update_url", ""))))
            except Exception:
                pass  # offline or no update source: try again later
        threading.Thread(target=work, daemon=True).start()
        self.after(6 * 3600 * 1000, self.check_updates)

    def _show_update(self, m):
        self._update = m
        if not m:
            return
        if m.get("needs_new_exe"):
            text = (f"Version {m['version']} needs a new download (bigger change). "
                    f"{m.get('notes', '')}").strip()
            self.update_btn.config(text="Download", command=lambda: __import__("webbrowser").open(
                m.get("download_page") or m["url"]))
        else:
            text = f"Update {m['version']} available. {m.get('notes', '')}".strip()
            self.update_btn.config(text="Update", command=self.install_update)
        self.update_msg.config(text=text)
        self.update_bar.pack(fill="x", padx=12, pady=(0, 4), after=self.update_bar.master.winfo_children()[0])

    def install_update(self):
        if not self._update or self.busy:
            return
        self.update_btn.config(state="disabled", text="Updating…")
        m = self._update

        def work():
            try:
                updater.install(m)
                self.q.put(("updated", None))
            except Exception as e:
                self.q.put(("update_failed", str(e)))
        threading.Thread(target=work, daemon=True).start()

    def _app_changed(self):
        name = self.app_name.get()
        self.cfg["trading_app"] = name
        settings.save(self.cfg)
        self._last_title, self._last_rect = "", None
        self._update_kind()
        if name == apps.AUTO:
            self.status.set("Watching the active window…")
        else:
            self.status.set(f"Scans will look for your {name} window.")

    def toggle_live(self):
        self.live = not self.live
        self.cfg["live_screen"] = self.live
        settings.save(self.cfg)
        self._paint_live()
        self._say("sys", "\nLive screen is ON: each message you send includes a picture of your screen "
                         "(this panel is left out). Ask me anything about what you see.\n" if self.live else
                         "\nLive screen is OFF: I can't see your screen unless you press Scan.\n")

    def _paint_live(self):
        if self.live:
            self.live_btn.config(text="●  Live screen ON", fg=C["red"])
            self.live_note.config(text="I see your screen with each message · tap to turn off")
        else:
            self.live_btn.config(text="○  Live screen off", fg=C["muted"])
            self.live_note.config(text="tap to let me see your screen")

    def _paint_timeframes(self):
        for t, b in self.tf_buttons.items():
            on = t == self.timeframe.get()
            b.config(bg=C["accent"] if on else C["field"], fg="#ffffff" if on else C["muted"],
                     activebackground=C["accent_hi"] if on else C["line"])

    def _say(self, tag, text):
        o = self.out
        o.config(state="normal")
        if self._typing_card is not None and self._typing_card.winfo_exists():
            o.insert(o.index(self._typing_card), text, tag)  # keep the typing dots last
        else:
            o.insert("end", text, tag)
        o.config(state="disabled")
        self._scroll_to_end()
    @staticmethod
    def _autoscrollbar(sb, first, last):
        """Only show the scrollbar when the chat is longer than the window."""
        if float(first) <= 0.0 and float(last) >= 1.0:
            sb.pack_forget()
        elif not sb.winfo_ismapped():
            sb.pack(side="right", fill="y", before=sb.master.winfo_children()[-1])
        sb.set(first, last)

    def _scroll_to_end(self):
        """Glide to the newest message instead of jumping."""
        if getattr(self, "_scrolling", False):
            return
        self._scrolling = True

        def step():
            top, bottom = self.out.yview()
            if bottom >= 0.999:
                self._scrolling = False
                return
            self.out.yview_moveto(top + max((1.0 - bottom) * 0.35, 0.002))
            self.after(16, step)
        self.after(16, step)

    def _user_bubble(self, text):
        b = ui.Bubble(self.out, text, int(self._chat_width() * 0.8), bg=C["bg"], fill=C["you"], fg="#ffffff",
                      font=(FONT, 10), gradient=GRAD_USER)
        ui.forward_wheel(b, self.out)
        self._embed(b, right=True, pady=4)
    def _signals(self, signals):
        for s in signals:
            tag, mark = ("sig_up", "▲") if s.vote > 0 else ("sig_dn", "▼") if s.vote < 0 else ("sig_flat", "•")
            self.q.put((tag, f"  {mark} {s.strategy}: {s.detail}\n"))

    def _highlight(self, o):
        """Colour the verdict, section headings and key levels in an AI answer."""
        start = "1.0"
        rules = [(r"ENTER LONG", "long"), (r"ENTER SHORT", "short"), (r"VERDICT: *WAIT\b", None),
                 (r"\bAVOID\b", "avoid"), (r"^(PLAN|TECHNICALS|NEWS & EVENTS|WHAT I SEE ON YOUR CHART|"
                                           r"WHAT WOULD CHANGE MY MIND|MARKET MOOD|YOUR MARKETS|ON THE RADAR|"
                                           r"ONE IDEA TO WATCH)\s*:?\s*$", "h"),
                 (r"^Stop loss:", "stop"), (r"^Target 1:|Target 2:", "target"), (r"^Entry:", "entry")]
        for pat, tag in rules:
            idx = start
            while True:
                count = tk.IntVar()
                idx = o.search(pat, idx, "end", regexp=True, count=count)
                if not idx or count.get() == 0:
                    break
                end = f"{idx}+{count.get()}c"
                if tag is None:  # WAIT: colour only the word
                    w = o.search("WAIT", idx, end)
                    o.tag_add("wait", w, f"{w}+4c")
                else:
                    o.tag_add(tag, idx, end)
                idx = end
    # ---------- show / hide ----------
    def hide(self):
        self.withdraw()
        self.visible = False

    def show(self):
        self.deiconify()
        self.attributes("-topmost", True)
        self.lift()
        self.focus_force()
        self.entry.focus_set()
        self.visible = True

    def toggle(self):
        self.hide() if self.visible else self.show()

    def _register_hotkeys(self):
        try:
            import keyboard
        except ImportError:
            self.status.set("Hotkeys off: run  pip install keyboard")
            return

        def on_analyse():  # grab the title *before* the panel takes focus
            inst = instrument.detect(instrument.active_window_title())
            self.q.put(("hotkey_analyse", inst.symbol if inst else None))

        keyboard.add_hotkey(HOTKEY_TOGGLE, lambda: self.q.put(("toggle", None)))
        keyboard.add_hotkey(HOTKEY_ANALYSE, on_analyse)
        keyboard.add_hotkey(HOTKEY_SCAN, lambda: self.q.put(("hotkey_scan", capture.foreground_rect())))

    # ---------- detection ----------
    def _current(self):
        return instrument.detect(self.symbol.get())

    def _update_kind(self):
        inst = self._current()
        app = apps.get(self.app_name.get())
        if app and app["kind"] == "memecoin":
            self.kind.set("MEMECOIN")
            self.badge.config(bg="#a855f7")
            return
        self.kind.set(inst.asset_class.upper() if inst else "UNKNOWN")
        if getattr(self, "_prefetch", None):
            self.after_cancel(self._prefetch)
        if inst and self.cfg.get("provider") != "claude" and news.cached(inst) is None:
            # fetch headlines in the background once typing settles, so chat replies start instantly
            self._prefetch = self.after(1500, lambda: threading.Thread(
                target=news.headlines, args=(inst,), daemon=True).start())
        self.badge.config(bg=BADGE.get(inst.asset_class, C["line"]) if inst else C["line"])

    def _poll_window(self):
        if desktop.show_requested():  # the icon was clicked again while we're running
            self.show()
        if self.auto.get() and not self.busy:
            title = instrument.active_window_title()
            chosen = self.app_name.get()
            if chosen != apps.AUTO and title and not apps.title_matches(chosen, title):
                title = ""  # ignore windows that aren't the chosen app
            if title and capture.is_ignored(title):
                title = ""  # WinRAR, Explorer, this panel… never a chart
            if title:
                self._last_rect = capture.foreground_rect() or self._last_rect
            if title and TITLE not in title and title != self._last_title:
                self._last_title = title
                inst = instrument.detect(title)
                if inst and inst.symbol != self.symbol.get():
                    self.symbol.set(inst.symbol)
                    self.status.set(f"Detected from: {title[:60]}")
        self.after(1500, self._poll_window)

    # ---------- chat & analysis ----------
    def _conversation(self):
        if self.convo is None:
            self.convo = advisor.Conversation(advisor.make_provider(self.cfg), self.prof)
        return self.convo

    # ---------- greeting & suggestions ----------
    def _greet(self):
        import datetime
        h = datetime.datetime.now().hour
        part = "Good morning" if 5 <= h < 12 else "Good afternoon" if 12 <= h < 18 else "Good evening"
        p = self.prof
        name = profile.first_name(p)
        if p.get("done"):
            sub = profile.greeting_line(p)
            if p.get("goal_short"):
                sub += f"\nGoal: {p['goal_short']}"
            chips = (p.get("markets") or [])[:4] + ([p["style"].split(" (")[0]] if p.get("style") else [])
        else:
            sub = "I'm your AI trading partner. I read your charts, follow the news and help you plan every trade."
            chips = []
        hero = ui.HeroCard(self.out, self.out, C["bg"], GRAD_HERO, f"{part}{', ' + name if name else ''} 👋",
                           sub, chips, font=FONT)
        hero.set_width(self._chat_width() - 30)
        self._embed(hero, pady=2)
        self._embeds.append(("hero", hero))
        if os.environ.get("PYTHONHOME") and not getattr(self, "_tip_shown", False) and not p.get("done"):
            self._tip_shown = True
            self._say("tip", "\nTip: Trading Assistant is installed on your PC. Next time open it from the "
                             "Trading Assistant icon on your desktop, Start menu or taskbar.\n")
        import datetime as _d
        if not p.get("done") and p.get("skipped") != _d.date.today().isoformat():
            self.after(400, self._onboard_intro)
        else:
            self._show_suggestions()
    def _suggestions(self):
        qs = profile.suggestions(self.prof)
        if self.live:
            qs = ["What can you see on my screen right now?"] + qs[:2]
        return qs
    def _show_suggestions(self):
        self._show_chips(self._suggestions())

    def _show_chips(self, questions, follow=False, handler=None):
        for w in self.chips.winfo_children():
            w.destroy()
        if follow:
            tk.Label(self.chips, text="Ask next", bg=C["bg"], fg=C["muted"], font=(FONT, 8, "bold")).pack(anchor="w")
        for q in questions:
            act = (lambda q=q: handler(q)) if handler else (lambda q=q: self._ask_suggestion(q))
            chip = ui.Pill(self.chips, ("↳  " + q) if follow else q, act, bg=C["bg"], fill=C["chip"],
                           hover=C["field"], border=C["line"], hover_border=C["accent"], fg=C["text"],
                           font=(FONT, 9))
            chip.pack(fill="x", pady=2)
        if not self.chips.winfo_ismapped():
            self.chips.pack(side="bottom", fill="x", padx=12, pady=(8, 0), after=self._input_box)
    def _hide_suggestions(self):
        self.chips.pack_forget()

    def _ask_suggestion(self, q):
        if self.busy or getattr(self, "_say_busy", False):
            return
        if q.startswith("☀"):
            return self.run_briefing()
        self.entry.delete("1.0", "end")
        self.entry.insert("1.0", q)
        self.send_chat()
    def _show_typing(self):
        self._hide_typing()
        tc = ui.TypingCard(self.out, self.out, bg=C["bg"], fill=C["ai"], border=C["ai_border"], dot=C["line"],
                           dot_hi=C["accent_hi"], avatar_colors=GRAD_AI)
        self._embed(tc, pady=4)
        self._typing_card = tc
    def _hide_typing(self):
        tc, self._typing_card = self._typing_card, None
        if tc is None:
            return
        try:
            o = self.out
            o.config(state="normal")
            idx = o.index(tc)
            o.delete(idx, f"{idx}+2c")
            o.config(state="disabled")
        except tk.TclError:
            pass
        tc.destroy()
    def _show_mode(self):
        mode = ("Claude (paid, live web search)" if self.cfg["provider"] == "claude"
                else "Gemini (free, news from Google News + Yahoo)")
        self._say("sys", f"AI: {mode}. Change it in Settings.\n")

    def open_settings(self):
        if self.busy:
            return
        self.show()

        def saved(cfg):
            self.cfg = cfg
            self.convo = None  # start a fresh conversation with the new AI
            self._show_mode()

        settings.open_window(self, self.cfg, saved)

    def new_chat(self):
        if self.busy or getattr(self, "_say_busy", False):
            return
        if self.convo:
            self.convo.clear()
        self.onb = None
        self._card = None
        self.out.config(state="normal")
        self.out.delete("1.0", "end")
        self.out.config(state="disabled")
        for _, w in self._embeds:
            w.destroy()
        self._embeds = []
        self._greet()
    def _start(self, job):
        if self.busy:
            return
        self.busy = True
        self._card, self._in_trailer, self._pend = None, False, ""
        self.analyse_btn.config(state="disabled")
        self.brief_btn.config(state="disabled")
        self.send_btn.config_state(False)
        self.scan_btn.config(state="disabled")

        def work():
            trailer = None
            try:
                job()
                trailer = getattr(self.convo, "last_trailer", None)
            except Exception as e:  # show data/API errors in the chat
                self.q.put(("sys", f"\n[Error: {friendly_error(e)}]\n"))
            self.q.put(("done", trailer))

        threading.Thread(target=work, daemon=True).start()
    def _on_enter(self, event):
        if event.state & 0x0001:  # Shift held: newline
            return None
        self.send_chat()
        return "break"

    def send_chat(self):
        text = self.entry.get("1.0", "end").strip()
        if not text or self.busy or getattr(self, "_say_busy", False):
            return
        self.entry.delete("1.0", "end")
        if self.onb is not None:  # answering a get-to-know-you question
            return self._onb_answer(text)
        self._hide_suggestions()
        self._user_bubble(text)
        inst, tf = self._current(), self.timeframe.get()
        panel_rect = capture.own_window_rect(self) if self.live else None
        live = self.live

        self._show_typing()

        def job():
            screen = None
            if live:  # a fresh picture of the screen, with this panel blanked out
                try:
                    screen = capture.grab_screen(panel_rect)
                except Exception as e:
                    self.q.put(("sys", f"(Couldn't capture your screen: {e})\n"))
            self._conversation().ask(text, inst, tf, lambda t: self.q.put(("ai", t)), screen=screen)
            self.q.put(("ai", "\n"))

        self._start(job)

    def run_analysis(self):
        if self.busy:
            return
        app = apps.get(self.app_name.get())
        if app and app["kind"] == "memecoin":
            self.scan_screen()  # no price feed for memecoins: read the chart instead
            return
        inst = self._current()
        if not inst:
            self._say("sys", "\nI can't tell what that instrument is. Try EURUSD, XAUUSD, ESZ2026, "
                             "AAPL, or AAPL 190 C 2026-06-20.\n")
            return
        tf = self.timeframe.get()
        self._hide_suggestions()
        self._user_bubble(f"Analyse {inst.describe()} on {tf}")
        self._show_typing()

        def job():
            self.q.put(("sys", "Running strategies…\n"))
            rep = strategies.run(inst, tf)
            self.q.put(("sys", f"Price {rep.last_price:.5g}  ·  strategy score {rep.score:+d}/6\n"))
            self._signals(rep.signals)
            self.q.put(("sys", "Checking the news…\n\n"))
            self._conversation().analyse(inst, tf, rep.to_dict(),
                                         lambda t: self.q.put(("ai", t)))
            self.q.put(("ai", "\n"))

        self._start(job)

    # ---------- screen scan ----------
    def scan_screen(self, rect=None):
        """Hide the panel, screenshot the trading window, then analyse chart + strategies + news."""
        if self.busy:
            return
        was_visible = self.visible
        self.withdraw()
        self.update()
        app = apps.get(self.app_name.get())
        if app:  # find the chosen app's window and bring it to the front
            found, title = capture.find_window(app["match"])
            if found:
                rect, self._last_title = found, title
            elif was_visible:
                self._say("sys", f"\nI couldn't find an open {self.app_name.get()} window, so I'm scanning "
                                 "the window in front.\n")
        if not rect:  # the real window in front of the screen (skips WinRAR, Explorer, hidden windows)
            front, title = capture.top_window()
            if front:
                rect, self._last_title = front, title
        rect = rect or self._last_rect

        def shoot():
            try:
                img = capture.grab(rect)
            except Exception as e:
                img, err = None, e
            if was_visible or img is not None:
                self.show()
            if img is None:
                self._say("sys", f"\n[Couldn't take a screenshot: {err}]\n")
                return
            self._analyse_image(img)

        self.after(350, shoot)  # give Windows a moment to repaint without the panel

    def _analyse_image(self, img: bytes):
        self._hide_suggestions()
        self._user_bubble("Scan my chart and analyse it")
        self._show_typing()
        tf_now = self.timeframe.get()
        app_name = self.app_name.get()
        if app_name == apps.AUTO:  # work out the site from the window title
            app_name = apps.detect_app(self._last_title) or apps.AUTO
        app = apps.get(app_name)
        meme = bool(app and app["kind"] == "memecoin")
        title_inst = None if meme or not self._last_title else instrument.detect(self._last_title)
        hint = app["hint"] if app else apps.GENERAL_HINT
        context = f"{app_name}. {hint}" if app else "Platform not known yet. " + apps.GENERAL_HINT

        def job():
            import time
            from concurrent.futures import ThreadPoolExecutor
            nonlocal app, app_name, meme, context
            t0 = time.time()
            convo = self._conversation()
            inst, tf = None, tf_now
            # Always read the MAIN chart from the screenshot: a window title, the symbol box or an
            # open position in another instrument (e.g. gold) must never override what's charted.
            self.q.put(("sys", "Reading your chart…\n"))
            title_hint = (f" The window title is \"{self._last_title[:120]}\" but it can be stale or name "
                          "another instrument; trust the chart itself.") if self._last_title else ""
            try:
                seen = convo.identify(img, hint + title_hint)
            except Exception:
                seen = {}
            if not app:  # recognised the platform from the screenshot itself
                found = apps.detect_app(str(seen.get("platform") or ""))
                if found:
                    app_name, app = found, apps.get(found)
                    meme = app["kind"] == "memecoin"
                    context = f"{app_name}. {app['hint']}"
            sym = str(seen.get("symbol") or "").strip()
            if not meme:
                inst = instrument.detect(sym) if sym else None
                if inst is None and not sym:
                    inst = title_inst  # couldn't read the chart at all: fall back to the window title
            tf = closest_timeframe(seen.get("timeframe")) or tf_now
            label = inst.describe() if inst else (sym or "unknown instrument")
            others = [str(o) for o in (seen.get("other_instruments") or []) if str(o).strip()][:6]
            self.q.put(("sys", f"I see: {label}, {seen.get('timeframe') or '?'} chart"
                               + (f", price {seen['price']}" if seen.get("price") else "")
                               + (f", market cap {seen['market_cap']}" if seen.get("market_cap") else "")
                               + (f" on {app_name}" if app else (f" on {seen['platform']}" if seen.get("platform") else ""))
                               + "\n"))
            if others:
                self.q.put(("sys", f"Also on screen (not the chart): {', '.join(others)}\n"))
            context = (context + f"\nMAIN CHART (the subject of this analysis): {sym or label}."
                       + (f" Other instruments visible on screen, e.g. open positions or watchlist, are NOT "
                          f"the subject; mention them only as context: {', '.join(others)}." if others else ""))
            if meme and sym:
                self.q.put(("set_symbol", (sym.upper()[:20], tf)))
            if not meme:
                self.q.put(("set_symbol", (inst.symbol if inst else None, tf)))
            if meme:
                self.q.put(("sys", "Memecoin: analysing from your screen (no market price feed for these).\n"))

            report = None
            if inst:
                self.q.put(("sys", f"Running strategies and fetching news…\n"))
                pool = ThreadPoolExecutor(2)  # price data and headlines at the same time
                rep_f = pool.submit(strategies.run, inst, tf)
                news_f = None if convo.provider.has_web_search else pool.submit(news.headlines, inst)
                try:
                    rep = rep_f.result(timeout=30)
                    report = rep.to_dict()
                    try:  # sanity check: the price feed must roughly match the chart on screen
                        shown = float(str(seen.get("price")).replace(",", ""))
                        ratio = shown / rep.last_price if rep.last_price else 1
                        if shown > 0 and not (0.33 < ratio < 3):
                            report = None
                            self.q.put(("sys", "(Price data didn't match your chart, so I'm using the "
                                               "screenshot only.)\n"))
                    except (TypeError, ValueError):
                        pass
                    if report:
                        self.q.put(("sys", f"Strategy score {rep.score:+d}/6\n"))
                        self._signals(rep.signals)
                except Exception as e:
                    msg = "took too long" if type(e).__name__ == "TimeoutError" else str(e)
                    self.q.put(("sys", f"(No price data: {msg}. Using the screenshot only.)\n"))
                if news_f:
                    try:
                        news_f.result(timeout=15)
                    except Exception:
                        pass  # analyse() copes without headlines
                pool.shutdown(wait=False)
            self.q.put(("sys", f"Writing the analysis… ({time.time() - t0:.0f}s so far)\n\n"))
            convo.analyse(inst, tf, report, lambda t: self.q.put(("ai", t)), image=img, context=context)
            self.q.put(("sys", f"\n(Done in {time.time() - t0:.0f}s)\n"))

        self._start(job)

    # ---------- 2.0 look: header, text styles, embedded cards ----------
    def _draw_header(self):
        h = self.head
        h.delete("all")
        w = max(h.winfo_width(), 200)
        ui.gradient_round_rect(h, 0, 0, w, 60, 0, GRAD_HEAD, step=3)
        h.create_line(0, 59, w, 59, fill=C["line"])
        x = 14
        if self._logo:
            h.create_image(x + 13, 30, image=self._logo)
            x += 36
        h.create_text(x, 21, text="Trading Assistant", anchor="w", fill="#ffffff", font=(FONT, 12, "bold"))
        self._dot = h.create_oval(x, 37, x + 7, 44, fill=C["green"], outline="")
        name = profile.first_name(self.prof)
        h.create_text(x + 12, 41, text=(f"{name}'s AI trading partner" if name else "Your AI trading partner")
                      + "  ·  online", anchor="w", fill="#aab6d6", font=(FONT, 8))
        rx = w - 12
        for text, cmd in (("✕", self.destroy), ("—", self.hide), ("⚙", self.open_settings)):
            t = h.create_text(rx, 30, text=text, anchor="e", fill="#aab6d6", font=(FONT, 12))
            h.tag_bind(t, "<Button-1>", lambda e, c=cmd: c())
            h.tag_bind(t, "<Enter>", lambda e, t=t: (h.itemconfig(t, fill="#ffffff"), h.config(cursor="hand2")))
            h.tag_bind(t, "<Leave>", lambda e, t=t: (h.itemconfig(t, fill="#aab6d6"), h.config(cursor="")))
            rx -= 30
        # the trader's avatar: opens their profile
        cx, cy, r = rx - 10, 30, 15
        for i in range(8):
            pad = i * 1.6
            col = ui.mix(GRAD_ME[0], GRAD_ME[1], i / 8)
            h.create_oval(cx - r + pad, cy - r + pad, cx + r - pad, cy + r - pad, fill=col, outline=col, tags="me")
        h.create_text(cx, cy, text=profile.initials(self.prof) or "👤", fill="#ffffff", font=(FONT, 9, "bold"),
                      tags="me")
        h.tag_bind("me", "<Button-1>", lambda e: self.open_profile())
        h.tag_bind("me", "<Enter>", lambda e: h.config(cursor="hand2"))
        h.tag_bind("me", "<Leave>", lambda e: h.config(cursor=""))

    def _paint_placeholder(self):
        if self.symbol.get().strip():
            self._ph.place_forget()
        else:
            self._ph.place(x=2, y=8)

    def _pulse(self):
        try:
            self._pulse_on = not self._pulse_on
            self.head.itemconfig(self._dot, fill=C["green"] if self._pulse_on else "#166534")
        except (tk.TclError, AttributeError):
            pass
        self.after(900, self._pulse)

    @staticmethod
    def _style_text(o):
        o.tag_config("ai", foreground=C["text"])
        o.tag_config("sys", foreground=C["muted"], font=(FONT, 9), lmargin1=40, lmargin2=40)
        o.tag_config("tip", foreground=C["amber"], font=(FONT, 9), lmargin1=4, lmargin2=4)
        o.tag_config("note", foreground="#c4b5fd", font=(FONT, 9, "italic"), lmargin1=40, lmargin2=40)
        o.tag_config("right", justify="right", spacing1=8, spacing3=4, rmargin=2)
        o.tag_config("sig_up", foreground=C["green"], font=(FONT, 9), lmargin1=40, lmargin2=52)
        o.tag_config("sig_dn", foreground=C["red"], font=(FONT, 9), lmargin1=40, lmargin2=52)
        o.tag_config("sig_flat", foreground=C["muted"], font=(FONT, 9), lmargin1=40, lmargin2=52)
        o.tag_config("h", foreground=C["accent_hi"], font=(FONT, 9, "bold"), spacing1=8)
        o.tag_config("long", foreground="#0b1a10", background=C["green"], font=(FONT, 11, "bold"))
        o.tag_config("short", foreground="#ffffff", background=C["red"], font=(FONT, 11, "bold"))
        o.tag_config("wait", foreground="#1a1203", background=C["amber"], font=(FONT, 11, "bold"))
        o.tag_config("avoid", foreground="#ffffff", background="#6b7280", font=(FONT, 11, "bold"))
        o.tag_config("stop", foreground=C["red"], font=(FONT, 10, "bold"))
        o.tag_config("target", foreground=C["green"], font=(FONT, 10, "bold"))
        o.tag_config("entry", foreground=C["accent_hi"], font=(FONT, 10, "bold"))

    def _chat_width(self):
        w = self.out.winfo_width()
        return w if w > 100 else WIDTH - 40

    def _on_chat_resize(self):
        if getattr(self, "_resize_job", None):
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(120, self._relayout)

    def _relayout(self):
        self._resize_job = None
        w = self._chat_width()
        alive = []
        for kind, wd in self._embeds:
            if not wd.winfo_exists():
                continue
            alive.append((kind, wd))
            if kind == "hero":
                wd.set_width(w - 30)
            elif kind == "card" and abs(wd.width - (w - 74)) > 4:
                wd.set_width(w - 74)
        self._embeds = alive

    def _embed(self, widget, right=False, pady=5):
        o = self.out
        o.config(state="normal")
        if o.index("end-1c") != "1.0" and o.get("end-2c") != "\n":
            o.insert("end", "\n")
        o.window_create("end", window=widget, pady=pady)
        o.insert("end", "\n", "right" if right else "ai")
        if right:
            o.tag_add("right", "end-2l linestart", "end-1c")
        o.config(state="disabled")
        self._scroll_to_end()

    def _new_card(self):
        card = ui.AICard(self.out, self.out, self._chat_width() - 74, bg=C["bg"], fill=C["ai"],
                         border=C["ai_border"], avatar_colors=GRAD_AI, style=self._style_text,
                         font=(FONT, 10))
        self._embed(card)
        self._embeds.append(("card", card))
        return card

    def _ai_say(self, text, then=None, speed=5):
        """A message from the assistant typed out quickly (used for the get-to-know-you chat)."""
        card = self._new_card()
        self._say_busy = True

        def step(i=0):
            if not card.winfo_exists():
                return
            card.insert(text[i:i + speed])
            if i + speed < len(text):
                self.after(12, step, i + speed)
            else:
                self._say_busy = False
                card.refresh()
                self._scroll_to_end()
                if then:
                    then()
        step()

    def _feed(self, chunk):
        """Stream AI text into its card, hiding the trailer (follow-up questions / notes)."""
        if self._in_trailer:
            return
        s, self._pend = self._pend + chunk, ""
        i = s.find("»»")
        if i >= 0:
            s, self._in_trailer = s[:i], True
        elif s.endswith("»"):
            s, self._pend = s[:-1], "»"
        s = clean_markdown(s)
        if not s:
            return
        if self._card is None:
            if not s.strip():
                return
            self._hide_typing()
            self._card = self._new_card()
            s = s.lstrip("\n")
        self._card.insert(s)
        self._scroll_to_end()

    def _finish_reply(self):
        card, self._card = self._card, None
        self._in_trailer, self._pend = False, ""
        if not card or not card.winfo_exists():
            return
        t = card.t
        text = t.get("1.0", "end-1c")
        extra = len(text) - len(text.rstrip())
        if extra:
            t.delete(f"end-1c-{extra}c", "end-1c")
        self._highlight(t)
        card.refresh()
        self._scroll_to_end()

    def _handle_trailer(self, trailer):
        trailer = trailer or {}
        for note in trailer.get("notes") or []:
            if profile.add_note(self.prof, note):
                profile.save(self.prof)
                self._say("note", f"📝 Noted for next time: {note}\n")
        if trailer.get("notes") and self.convo:
            self.convo.set_profile(self.prof)
        qs = trailer.get("questions") or []
        if self.onb is None:
            self._show_chips(qs, follow=True) if qs else self._show_suggestions()

    # ---------- profile & getting to know the trader ----------
    def open_profile(self):
        def saved(p):
            self.prof = p
            if self.convo:
                self.convo.set_profile(p)
            self._draw_header()
            self._say("note", "✓ Profile saved. I'll tailor everything to it.\n")
            if self.onb is None:
                self._show_suggestions()
        profile_ui.open_window(self, self.prof, saved, redo=self.start_onboarding, colors=C, font=FONT)

    ONB_STEPS = [
        ("name", "text", "First things first: what should I call you?", [], True),
        ("markets", "multi", "Nice to meet you{name}! Which markets do you trade? Pick as many as you like, "
                             "then tap Done.", profile.MARKETS, False),
        ("sectors", "multi", "Which industries or sectors interest you most?", profile.SECTORS, True),
        ("style", "single", "How do you usually trade?", profile.STYLES, False),
        ("experience", "single", "How long have you been trading?", profile.EXPERIENCE, False),
        ("risk", "single", "How do you feel about risk?", profile.RISK, False),
        ("goal_short", "text", "What's your main goal for the next few months? Tap one or type your own.",
         profile.SHORT_GOALS, True),
        ("goal_long", "text", "And the big picture: where do you want trading to take you long term?",
         profile.LONG_GOALS, True),
        ("watchlist", "text", "Last one: any instruments you watch closely? Type them like XAUUSD, NAS100, "
                              "TSLA, BTC, or skip.", [], True),
    ]

    def _onboard_intro(self):
        self._hide_suggestions()

        def chips():
            self._show_chips(["Let's do it 🚀", "Maybe later"], handler=self._intro_choice)
        self._ai_say("Before we dive in, I'd love to get to know you, so I can tailor everything to how "
                     "you trade: your markets, your style, your goals. It takes about 30 seconds.", chips)

    def _intro_choice(self, choice):
        if choice.startswith("Let"):
            self.start_onboarding()
        else:
            import datetime
            self.prof["skipped"] = datetime.date.today().isoformat()
            profile.save(self.prof)
            self._hide_suggestions()
            self._ai_say("No problem! Tap your avatar at the top right whenever you want to set it up.",
                         self._show_suggestions)

    def start_onboarding(self):
        if self.busy:
            return
        self.onb = {"i": -1, "data": dict(self.prof)}
        self._hide_suggestions()
        self._onb_next()

    def _onb_step(self):
        return self.ONB_STEPS[self.onb["i"]]

    def _onb_next(self):
        o = self.onb
        while True:
            o["i"] += 1
            if o["i"] >= len(self.ONB_STEPS):
                return self._onb_finish()
            key = self._onb_step()[0]
            if key == "sectors" and "Stocks" not in (o["data"].get("markets") or []):
                continue
            break
        key, kind, question, options, can_skip = self._onb_step()
        name = profile.first_name(o["data"])
        question = question.replace("{name}", f", {name}" if name else "")
        self._ai_say(question, lambda: self._onb_chips())

    def _onb_chips(self):
        key, kind, question, options, can_skip = self._onb_step()
        self.onb["sel"] = [x for x in (self.onb["data"].get(key) or []) if x in options] if kind == "multi" else []
        if kind == "multi":
            self._show_option_grid(options, multi=True, skip=can_skip)
        elif kind == "single":
            self._show_option_grid(options, multi=False, skip=False)
        else:
            self._show_option_grid(options, multi=False, skip=can_skip)
        self.entry.focus_set()

    def _onb_answer(self, value):
        if self.onb is None:
            return
        key, kind, *_ = self._onb_step()
        data = self.onb["data"]
        if value is None:  # skipped
            shown = "Skip"
        elif kind == "multi":
            vals = value if isinstance(value, list) else [v.strip() for v in str(value).split(",") if v.strip()]
            data[key] = vals
            shown = ", ".join(vals)
        elif key == "watchlist":
            data[key] = profile.parse_watchlist(value)
            shown = ", ".join(data[key]) or value
        elif key == "name":
            data[key] = str(value).strip().title()[:40]
            shown = data[key]
        else:
            data[key] = str(value).strip()[:200]
            shown = data[key]
        self._hide_suggestions()
        self._user_bubble(shown or "Skip")
        self.after(250, self._onb_next)

    def _onb_finish(self):
        data = self.onb["data"]
        self.onb = None
        data["done"] = True
        self.prof.update(data)
        profile.save(self.prof)
        if self.convo:
            self.convo.set_profile(self.prof)
        self._draw_header()
        if not settings.is_ready(self.cfg):
            self._ai_say(f"All set{', ' + profile.first_name(self.prof) if profile.first_name(self.prof) else ''}! "
                         "I'll tailor my answers, scans and daily briefings to you. Add your free AI key in "
                         "Settings (⚙) and we're ready to go.", self._show_suggestions)
            return
        self._show_typing()
        self._start(lambda: self._conversation().welcome(lambda t: self.q.put(("ai", t))))

    def _show_option_grid(self, options, multi=False, skip=False):
        for w in self.chips.winfo_children():
            w.destroy()
        grid = tk.Frame(self.chips, bg=C["bg"])
        grid.pack(fill="x")
        pills = {}
        for i, opt in enumerate(options):
            pill = ui.Pill(grid, opt, lambda o=opt: self._option_clicked(o, multi, pills), bg=C["bg"],
                           fill=C["chip"], hover=C["field"], border=C["line"], hover_border=C["accent"],
                           fg=C["text"], font=(FONT, 9))
            pill.grid(row=i // 2, column=i % 2, sticky="ew", padx=(0 if i % 2 == 0 else 3, 3 if i % 2 == 0 else 0), pady=2)
            if multi and opt in self.onb.get("sel", []):
                pill.set_selected(True, C["accent_bg"], C["accent_hi"])
            pills[opt] = pill
        grid.columnconfigure(0, weight=1, uniform="c")
        grid.columnconfigure(1, weight=1, uniform="c")
        row = tk.Frame(self.chips, bg=C["bg"])
        row.pack(fill="x", pady=(4, 0))
        if multi:
            ui.Pill(row, "Done  ✓", lambda: self._onb_answer(list(self.onb["sel"])) if self.onb["sel"]
                    else self._onb_answer(None) if self._onb_step()[4] else None,
                    bg=C["bg"], fill=C["accent"], hover=C["accent_hi"], border=C["accent"],
                    hover_border=C["accent_hi"], fg="#ffffff", font=(FONT, 9, "bold")).pack(
                side="left", fill="x", expand=True, padx=(0, 3))
        if skip:
            ui.Pill(row, "Skip", lambda: self._onb_answer(None), bg=C["bg"], fill=C["chip"], hover=C["field"],
                    border=C["line"], hover_border=C["accent"], fg=C["muted"], font=(FONT, 9)).pack(
                side="left", fill="x", expand=True)
        if not self.chips.winfo_ismapped():
            self.chips.pack(side="bottom", fill="x", padx=12, pady=(8, 0), after=self._input_box)

    def _option_clicked(self, opt, multi, pills):
        if self.onb is None:
            return
        if not multi:
            return self._onb_answer(opt)
        sel = self.onb["sel"]
        if opt in sel:
            sel.remove(opt)
            pills[opt].set_selected(False)
        else:
            sel.append(opt)
            pills[opt].set_selected(True, C["accent_bg"], C["accent_hi"])

    # ---------- daily briefing ----------
    def run_briefing(self):
        if self.busy or self.onb is not None:
            return
        if not settings.is_ready(self.cfg):
            self.open_settings()
            return
        self._hide_suggestions()
        self._user_bubble("☀  Give me my daily briefing")
        self._show_typing()
        profile.mark_briefed(self.prof)

        def job():
            self.q.put(("sys", "Checking the markets, your watchlist and the news…\n"))
            self._conversation().briefing(lambda t: self.q.put(("ai", t)))
        self._start(job)

    def _drain(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "ai":
                    self._feed(val)
                elif kind in ("sys", "sig_up", "sig_dn", "sig_flat", "note"):
                    self._say(kind, val)
                elif kind == "done":
                    self._hide_typing()
                    self._finish_reply()
                    self.busy = False
                    self.analyse_btn.config(state="normal")
                    self.brief_btn.config(state="normal")
                    self.send_btn.config_state(True)
                    self.scan_btn.config(state="normal")
                    self._handle_trailer(val)
                elif kind == "update":
                    self._show_update(val)
                elif kind == "updated":
                    self.update_msg.config(text="Updated! Restarting…")
                    self.after(800, updater.restart)
                elif kind == "update_failed":
                    self.update_btn.config(state="normal", text="Retry")
                    self.update_msg.config(text=f"Update failed: {val}")
                elif kind == "set_symbol":
                    sym, tf = val
                    if sym:
                        self.symbol.set(sym)
                    if tf:
                        self.timeframe.set(tf)
                elif kind == "hotkey_scan":
                    self.scan_screen(val)
                elif kind == "toggle":
                    self.toggle()
                elif kind == "hotkey_analyse":
                    if val:
                        self.symbol.set(val)
                    self.show()
                    self.run_analysis()
        except queue.Empty:
            pass
        self.after(50, self._drain)


def friendly_error(e) -> str:
    t = str(e)
    if "503" in t or "UNAVAILABLE" in t or "overloaded" in t.lower():
        return "the AI is very busy right now. Give it a few seconds and try again"
    if "429" in t or "RESOURCE_EXHAUSTED" in t:
        return "you've hit the free AI limit for the moment. Wait a minute and try again"
    if "API key" in t or "401" in t or "403" in t:
        return "the AI key was rejected. Check it in Settings (⚙)"
    return t[:300]


def clean_markdown(text: str) -> str:
    """The panel shows plain text: drop markdown symbols the AI sometimes adds."""
    import re
    text = text.replace("**", "").replace("__", "")
    text = re.sub(r"(?m)^#{1,6}\s*", "", text)
    return re.sub(r"(?m)^(\s*)[*•]\s+", r"\1- ", text)


def closest_timeframe(text):
    """Map what the chart shows (5m, 1h, 4H, D, 1W…) to the strategy timeframes."""
    if not text:
        return None
    t = str(text).strip().lower().replace(" ", "")
    for k, v in {"w": "1W", "wk": "1W", "1w": "1W", "week": "1W", "d": "1D", "1d": "1D", "day": "1D",
                 "daily": "1D"}.items():
        if t == k:
            return v
    import re
    m = re.match(r"(\d+)\s*(m|min|h|hr|d|w)?$", t) or re.match(r"(\d+)\s*(m|min|h|hr|d|w)", t)
    if not m:
        return None
    n, u = int(m.group(1)), (m.group(2) or "m")[0]  # TradingView shows bare numbers as minutes
    minutes = n * {"m": 1, "h": 60, "d": 1440, "w": 10080}[u]
    if minutes <= 30:
        return "15m"
    if minutes < 1440:
        return "1h"
    return "1D" if minutes < 10080 else "1W"


def main():
    if not desktop.claim_single_instance():
        return  # already running: that copy pops up instead
    desktop.set_process_app_id()
    Panel().mainloop()


if __name__ == "__main__":
    main()
