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
from .version import APP_VERSION

TITLE = "Trading Assistant"
WIDTH = 460
HOTKEY_TOGGLE = "ctrl+alt+space"
HOTKEY_ANALYSE = "ctrl+alt+a"
HOTKEY_SCAN = "ctrl+alt+s"
FONT = "Segoe UI"
C = {  # dark theme
    "bg": "#0e121b", "card": "#151b27", "field": "#1d2535", "line": "#2a3447", "text": "#e6e9f0",
    "muted": "#8a93a6", "accent": "#3b82f6", "accent_hi": "#60a5fa", "accent_bg": "#1e3a8a",
    "you": "#25344f", "chip": "#18233a", "green": "#22c55e", "red": "#ef4444", "amber": "#f59e0b",
}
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
        # header
        head = tk.Frame(self, bg=C["bg"])
        head.pack(fill="x", padx=14, pady=(12, 6))
        logo = desktop.logo_png(22)
        if logo:
            try:
                self._logo = tk.PhotoImage(file=str(logo))
                tk.Label(head, image=self._logo, bg=C["bg"]).pack(side="left", padx=(0, 8))
            except tk.TclError:
                logo = None
        tk.Label(head, text=("" if logo else "◆ ") + "Trading Assistant", bg=C["bg"], fg=C["text"],
                 font=(FONT, 12, "bold")).pack(side="left")
        for text, cmd in (("✕", self.destroy), ("—", self.hide), ("⚙", self.open_settings)):
            self._btn(head, text, cmd, "link").pack(side="right")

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
        self.scan_btn = self._btn(bar, "◉  Scan my chart", self.scan_screen, "primary")
        self.scan_btn.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.analyse_btn = self._btn(bar, "Analyse", self.run_analysis)
        self.analyse_btn.pack(side="left", padx=(0, 6))
        self._btn(bar, "New chat", self.new_chat).pack(side="left")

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
        o = self.out
        o.tag_config("you", foreground="#ffffff", background=C["you"], font=(FONT, 10, "bold"),
                     lmargin1=60, lmargin2=60, rmargin=4, spacing1=10, spacing3=6)
        o.tag_config("ai", foreground=C["text"], lmargin1=2, lmargin2=2, spacing1=2)
        o.tag_config("sys", foreground=C["muted"], font=(FONT, 9))
        o.tag_config("tip", foreground=C["amber"], font=(FONT, 9))
        o.tag_config("typing", foreground=C["muted"], font=(FONT, 12, "bold"), spacing1=8)
        o.tag_config("right", justify="right", spacing1=10, spacing3=6, rmargin=2)
        for i in range(3):
            o.tag_config(f"dot{i}", foreground=C["muted"])
        o.tag_config("greet", foreground=C["text"], font=(FONT, 16, "bold"), spacing1=6)
        o.tag_config("ask", foreground=C["accent_hi"], font=(FONT, 12, "bold"), spacing3=4)
        o.tag_config("sig_up", foreground=C["green"], font=(FONT, 9))
        o.tag_config("sig_dn", foreground=C["red"], font=(FONT, 9))
        o.tag_config("sig_flat", foreground=C["muted"], font=(FONT, 9))
        o.tag_config("h", foreground=C["accent_hi"], font=(FONT, 9, "bold"), spacing1=8)
        o.tag_config("long", foreground="#0b1a10", background=C["green"], font=(FONT, 11, "bold"))
        o.tag_config("short", foreground="#ffffff", background=C["red"], font=(FONT, 11, "bold"))
        o.tag_config("wait", foreground="#1a1203", background=C["amber"], font=(FONT, 11, "bold"))
        o.tag_config("avoid", foreground="#ffffff", background="#6b7280", font=(FONT, 11, "bold"))
        o.tag_config("stop", foreground=C["red"], font=(FONT, 10, "bold"))
        o.tag_config("target", foreground=C["green"], font=(FONT, 10, "bold"))
        o.tag_config("entry", foreground=C["accent_hi"], font=(FONT, 10, "bold"))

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
        self.out.config(state="normal")
        self.out.insert("end", text, tag)
        self.out.config(state="disabled")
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
        width = self.out.winfo_width()
        width = width if width > 100 else WIDTH - 60
        b = ui.Bubble(self.out, text, int(width * 0.78), bg=C["bg"], fill=C["you"], fg="#ffffff",
                      font=(FONT, 10))
        self.out.config(state="normal")
        self.out.insert("end", "\n", "ai")
        self.out.window_create("end", window=b)
        self.out.insert("end", "\n", "right")
        # right-align the line holding the bubble
        self.out.tag_add("right", "end-2l linestart", "end-1c")
        self.out.config(state="disabled")
        self._scroll_to_end()

    def _signals(self, signals):
        for s in signals:
            tag, mark = ("sig_up", "▲") if s.vote > 0 else ("sig_dn", "▼") if s.vote < 0 else ("sig_flat", "•")
            self.q.put((tag, f"  {mark} {s.strategy}: {s.detail}\n"))

    def _highlight(self):
        """Colour the verdict, section headings and key levels in the latest answer."""
        o = self.out
        start = o.index("end-6000c")
        rules = [(r"ENTER LONG", "long"), (r"ENTER SHORT", "short"), (r"VERDICT: *WAIT\b", None),
                 (r"\bAVOID\b", "avoid"), (r"^(PLAN|TECHNICALS|NEWS & EVENTS|WHAT I SEE ON YOUR CHART|"
                                           r"WHAT WOULD CHANGE MY MIND)\s*$", "h"),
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
            self.convo = advisor.Conversation(advisor.make_provider(self.cfg))
        return self.convo

    # ---------- greeting & suggestions ----------
    def _greet(self):
        import datetime
        h = datetime.datetime.now().hour
        part = "Good morning" if 5 <= h < 12 else "Good afternoon" if h < 18 else "Good evening"
        self.out.config(state="normal")
        self.out.insert("end", f"{part}! 👋\n", "greet")
        self.out.insert("end", "What are we trading today?\n", "ask")
        self.out.insert("end", "Scan your chart, or tap a question below to get started.\n", "sys")
        if os.environ.get("PYTHONHOME") and not getattr(self, "_tip_shown", False):
            # started from the downloaded .exe (often inside WinRAR) rather than the installed shortcut
            self._tip_shown = True
            self.out.insert("end", "\nTip: Trading Assistant is now installed on your PC. Next time, open it "
                                   "from the Trading Assistant icon on your desktop or in the Start menu "
                                   "(you can pin it to the taskbar). You can delete the zip you downloaded.\n",
                            "tip")
        self.out.config(state="disabled")
        self._show_suggestions()

    def _suggestions(self):
        inst = self._current()
        thing = inst.describe().split(" (")[0] if inst else "gold"
        return [
            "Give me a summary of today's economic and political news that could move share prices",
            f"What's moving {thing} today, and should I be looking to buy or sell?",
            "What big market events are coming up this week, and which assets could they hit?",
        ] if not self.live else [
            "What can you see on my screen right now?",
            "Give me a summary of today's economic and political news that could move share prices",
            f"What's moving {thing} today, and should I be looking to buy or sell?",
        ]

    def _show_suggestions(self):
        for w in self.chips.winfo_children():
            w.destroy()
        for q in self._suggestions():
            chip = ui.Pill(self.chips, q, lambda q=q: self._ask_suggestion(q), bg=C["bg"], fill=C["chip"],
                           hover=C["field"], border=C["line"], hover_border=C["accent"], fg=C["text"],
                           font=(FONT, 9))
            chip.pack(fill="x", pady=3)
        if not self.chips.winfo_ismapped():
            self.chips.pack(side="bottom", fill="x", padx=12, pady=(8, 0), after=self._input_box)

    def _hide_suggestions(self):
        self.chips.pack_forget()

    def _ask_suggestion(self, q):
        if self.busy:
            return
        self.entry.delete("1.0", "end")
        self.entry.insert("1.0", q)
        self.send_chat()

    def _show_typing(self):
        self.out.config(state="normal")
        self.out.insert("end", "\n", "typing")
        for i in range(3):
            self.out.insert("end", "●", ("typing", f"dot{i}"))
            self.out.insert("end", "  ", "typing")
        self.out.insert("end", "\n", "typing")
        self.out.config(state="disabled")
        self._scroll_to_end()
        self._typing = True
        self._dot_frame = 0
        self._animate_dots()

    def _animate_dots(self):
        if not getattr(self, "_typing", False):
            return
        for i in range(3):  # a soft wave across the three dots
            on = (self._dot_frame % 3) == i
            self.out.tag_config(f"dot{i}", foreground=C["accent_hi"] if on else C["line"])
        self._dot_frame += 1
        self.after(280, self._animate_dots)

    def _hide_typing(self):
        if getattr(self, "_typing", False):
            r = self.out.tag_ranges("typing")
            if r:
                self.out.config(state="normal")
                self.out.delete(r[0], r[-1])
                self.out.insert(r[0], "\n", "ai")
                self.out.config(state="disabled")
            self._typing = False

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
        if self.busy:
            return
        if self.convo:
            self.convo.clear()
        self.out.config(state="normal")
        self.out.delete("1.0", "end")
        self.out.config(state="disabled")
        self._greet()

    def _start(self, job):
        if self.busy:
            return
        self.busy = True
        self.analyse_btn.config(state="disabled")
        self.send_btn.config_state(False)
        self.scan_btn.config(state="disabled")

        def work():
            try:
                job()
            except Exception as e:  # show data/API errors in the chat
                self.q.put(("sys", f"\n[Error: {e}]\n"))
            self.q.put(("done", None))

        threading.Thread(target=work, daemon=True).start()

    def _on_enter(self, event):
        if event.state & 0x0001:  # Shift held: newline
            return None
        self.send_chat()
        return "break"

    def send_chat(self):
        text = self.entry.get("1.0", "end").strip()
        if not text or self.busy:
            return
        self.entry.delete("1.0", "end")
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
            inst, tf = title_inst, tf_now
            if inst:  # window title already says what it is: skip the extra AI call
                self.q.put(("sys", f"Chart: {inst.describe()}" + (f" on {app_name}" if app else "") + "\n"))
            else:
                self.q.put(("sys", "Reading your chart…\n"))
                seen = convo.identify(img, hint)
                if not app:  # recognised the platform from the screenshot itself
                    found = apps.detect_app(str(seen.get("platform") or ""))
                    if found:
                        app_name, app = found, apps.get(found)
                        meme = app["kind"] == "memecoin"
                        context = f"{app_name}. {app['hint']}"
                inst = None if meme else (instrument.detect(str(seen.get("symbol") or "")) or self._current())
                tf = closest_timeframe(seen.get("timeframe")) or tf_now
                label = inst.describe() if inst else str(seen.get("symbol") or "unknown instrument")
                self.q.put(("sys", f"I see: {label}, {seen.get('timeframe') or '?'} chart"
                                   + (f", price {seen['price']}" if seen.get("price") else "")
                                   + (f", market cap {seen['market_cap']}" if seen.get("market_cap") else "")
                                   + (f" on {app_name}" if app else (f" on {seen['platform']}" if seen.get("platform") else ""))
                                   + "\n"))
                if meme and seen.get("symbol"):
                    self.q.put(("set_symbol", (str(seen["symbol"]).upper()[:20], tf)))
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

    def _drain(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "ai":
                    self._hide_typing()
                    self._say("ai", clean_markdown(val))
                elif kind in ("sys", "sig_up", "sig_dn", "sig_flat"):
                    self._say(kind, val)
                elif kind == "done":
                    self._hide_typing()
                    self._highlight()
                    self.busy = False
                    self.analyse_btn.config(state="normal")
                    self.send_btn.config_state(True)
                    self.scan_btn.config(state="normal")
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
