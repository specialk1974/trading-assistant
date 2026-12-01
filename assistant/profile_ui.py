"""The 'Your trading profile' window: edit everything the assistant knows about you."""
from __future__ import annotations

import tkinter as tk

from . import profile


def open_window(parent, prof: dict, on_save, redo=None, colors=None, font="Segoe UI"):
    C = colors or {}
    bg, card, field, line = C.get("bg", "#0a0e16"), C.get("card", "#121a29"), C.get("field", "#1a2335"), C.get("line", "#26314a")
    text, muted, accent = C.get("text", "#e8ecf4"), C.get("muted", "#8892a8"), C.get("accent", "#4f7cff")
    accent_bg = C.get("accent_bg", "#1d2b5e")

    win = tk.Toplevel(parent)
    win.title("Your trading profile")
    win.configure(bg=bg)
    win.attributes("-topmost", True)
    win.resizable(False, False)
    body = tk.Frame(win, bg=bg, padx=16, pady=12)
    body.pack(fill="both", expand=True)

    def heading(t, sub=None):
        tk.Label(body, text=t, bg=bg, fg=text, font=(font, 10, "bold")).pack(anchor="w", pady=(10, 2))
        if sub:
            tk.Label(body, text=sub, bg=bg, fg=muted, font=(font, 8)).pack(anchor="w")

    def entry(value, width=46):
        v = tk.StringVar(value=value)
        e = tk.Entry(body, textvariable=v, bg=field, fg=text, insertbackground=text, relief="flat",
                     font=(font, 10), width=width, highlightthickness=1, highlightbackground=line,
                     highlightcolor=accent)
        e.pack(anchor="w", fill="x", ipady=5)
        return v

    def toggles(options, chosen, cols):
        frame = tk.Frame(body, bg=bg)
        frame.pack(anchor="w", fill="x", pady=2)
        vars_ = {}
        for i, opt in enumerate(options):
            v = tk.BooleanVar(value=opt in (chosen or []))
            cb = tk.Checkbutton(frame, text=opt, variable=v, indicatoron=False, bg=field, fg=text,
                                selectcolor=accent_bg, activebackground=line, activeforeground=text,
                                relief="flat", bd=0, font=(font, 9), padx=8, pady=4, cursor="hand2",
                                highlightthickness=0, offrelief="flat", overrelief="flat")
            cb.grid(row=i // cols, column=i % cols, sticky="ew", padx=2, pady=2)
            vars_[opt] = v
        for c in range(cols):
            frame.columnconfigure(c, weight=1, uniform="t")
        return vars_

    def choice(options, value):
        v = tk.StringVar(value=value or options[0])
        om = tk.OptionMenu(body, v, *options)
        om.config(bg=field, fg=text, activebackground=line, activeforeground=text, relief="flat", bd=0,
                  highlightthickness=0, font=(font, 9), anchor="w", cursor="hand2")
        om["menu"].config(bg=field, fg=text, activebackground=accent, activeforeground="#fff", bd=0)
        om.pack(anchor="w", fill="x")
        return v

    tk.Label(body, text="Your trading profile", bg=bg, fg=text, font=(font, 14, "bold")).pack(anchor="w")
    tk.Label(body, text="I use this to tailor every answer, scan and briefing. It stays on your PC.",
             bg=bg, fg=muted, font=(font, 9)).pack(anchor="w")

    heading("Name")
    name = entry(prof.get("name", ""))
    heading("Markets you trade")
    markets = toggles(profile.MARKETS, prof.get("markets"), 4)
    heading("Sectors you like")
    sectors = toggles(profile.SECTORS, prof.get("sectors"), 3)
    heading("Style  ·  Experience  ·  Risk")
    style = choice(profile.STYLES, prof.get("style") if prof.get("style") in profile.STYLES else None)
    exp = choice(profile.EXPERIENCE, prof.get("experience") if prof.get("experience") in profile.EXPERIENCE else None)
    risk = choice(profile.RISK, prof.get("risk") if prof.get("risk") in profile.RISK else None)
    heading("Short-term goal")
    gs = entry(prof.get("goal_short", ""))
    heading("Long-term goal")
    gl = entry(prof.get("goal_long", ""))
    heading("Watchlist", "Separate with commas, e.g. XAUUSD, NAS100, TSLA, BTC")
    wl = entry(", ".join(prof.get("watchlist") or []))
    heading("Things I've learned about you", "One per line. Delete any you don't want me to remember.")
    notes = tk.Text(body, height=4, width=46, bg=field, fg=text, insertbackground=text, relief="flat",
                    font=(font, 9), highlightthickness=1, highlightbackground=line, highlightcolor=accent, wrap="word")
    notes.insert("1.0", "\n".join(prof.get("notes") or []))
    notes.pack(anchor="w", fill="x")

    btns = tk.Frame(body, bg=bg)
    btns.pack(fill="x", pady=(14, 0))

    def save():
        prof.update(
            name=name.get().strip()[:40], markets=[k for k, v in markets.items() if v.get()],
            sectors=[k for k, v in sectors.items() if v.get()], style=style.get(), experience=exp.get(),
            risk=risk.get(), goal_short=gs.get().strip()[:200], goal_long=gl.get().strip()[:200],
            watchlist=profile.parse_watchlist(wl.get()),
            notes=[n.strip() for n in notes.get("1.0", "end").splitlines() if n.strip()][-25:], done=True)
        profile.save(prof)
        win.destroy()
        on_save(prof)

    def redo_chat():
        win.destroy()
        if redo:
            redo()

    def btn(t, cmd, primary=False):
        b = tk.Button(btns, text=t, command=cmd, bg=accent if primary else field, fg="#ffffff" if primary else text,
                      activebackground=line, activeforeground=text, relief="flat", bd=0, padx=14, pady=6,
                      font=(font, 10, "bold" if primary else "normal"), cursor="hand2")
        b.pack(side="right" if primary else "left", padx=(6, 0) if primary else (0, 6))
        return b

    btn("Save", save, primary=True)
    if redo:
        btn("Redo the intro chat", redo_chat)
    btn("Cancel", win.destroy)
    win.update_idletasks()
    x = max(parent.winfo_rootx() - win.winfo_width() - 10, 0)
    win.geometry(f"+{x}+{max(parent.winfo_rooty(), 0)}")
    win.focus_force()
    return win
