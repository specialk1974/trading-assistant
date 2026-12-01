"""Settings stored in %APPDATA%\\TradingAssistant\\settings.json, plus the settings window."""
from __future__ import annotations

import json
import os
import webbrowser
from pathlib import Path

from .advisor import GEMINI_MODEL, OLD_DEFAULT_MODELS

DIR = Path(os.environ.get("APPDATA", Path.home())) / "TradingAssistant"
FILE = DIR / "settings.json"
GEMINI_KEY_URL = "https://aistudio.google.com/apikey"
CLAUDE_KEY_URL = "https://console.anthropic.com/settings/keys"

DEFAULTS = {"provider": "gemini", "gemini_key": "", "claude_key": "", "gemini_model": GEMINI_MODEL}


def load() -> dict:
    cfg = dict(DEFAULTS)
    try:
        cfg.update(json.loads(FILE.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    if cfg.get("gemini_model") in OLD_DEFAULT_MODELS:
        cfg["gemini_model"] = GEMINI_MODEL  # move off an old default that is often overloaded
    if not cfg["claude_key"]:
        cfg["claude_key"] = os.environ.get("ANTHROPIC_API_KEY", "")
    if not cfg["gemini_key"]:
        cfg["gemini_key"] = os.environ.get("GEMINI_API_KEY", "")
    return cfg


def save(cfg: dict):
    DIR.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(cfg, indent=1), encoding="utf-8")


def is_ready(cfg: dict) -> bool:
    return bool(cfg.get("claude_key") if cfg.get("provider") == "claude" else cfg.get("gemini_key"))


def open_window(parent, cfg: dict, on_save):
    import tkinter as tk
    from tkinter import ttk

    win = tk.Toplevel(parent)
    win.title("Settings")
    win.configure(bg="#0e121b", padx=6, pady=6)
    win.attributes("-topmost", True)
    win.resizable(False, False)
    pad = {"padx": 10, "pady": 4}
    prov = tk.StringVar(value=cfg["provider"])
    gkey = tk.StringVar(value=cfg["gemini_key"])
    ckey = tk.StringVar(value=cfg["claude_key"])

    ttk.Label(win, text="Choose your AI", font=("Segoe UI", 11, "bold")).pack(anchor="w", **pad)

    f1 = ttk.LabelFrame(win, text="")
    f1.pack(fill="x", **pad)
    ttk.Radiobutton(f1, text="FREE: Google Gemini (recommended to start)", variable=prov,
                    value="gemini").pack(anchor="w", **pad)
    ttk.Label(f1, text="1. Click the button and sign in with a Google account.\n"
                       "2. Click \"Create API key\", copy it, and paste it below.",
                style="Muted.TLabel").pack(anchor="w", padx=28)
    ttk.Button(f1, text="Get my free Gemini key", command=lambda: webbrowser.open(GEMINI_KEY_URL)).pack(
        anchor="w", padx=28, pady=4)
    ttk.Entry(f1, textvariable=gkey, width=52, show="•").pack(anchor="w", padx=28, pady=(0, 8))

    f2 = ttk.LabelFrame(win, text="")
    f2.pack(fill="x", **pad)
    ttk.Radiobutton(f2, text="PAID: Claude (deeper live web search, a few cents per analysis)",
                    variable=prov, value="claude").pack(anchor="w", **pad)
    ttk.Button(f2, text="Get a Claude key", command=lambda: webbrowser.open(CLAUDE_KEY_URL)).pack(
        anchor="w", padx=28, pady=4)
    ttk.Entry(f2, textvariable=ckey, width=52, show="•").pack(anchor="w", padx=28, pady=(0, 8))

    msg = tk.StringVar()
    ttk.Label(win, textvariable=msg, foreground="#ef4444").pack(**pad)

    def do_save():
        cfg.update(provider=prov.get(), gemini_key=gkey.get().strip(), claude_key=ckey.get().strip())
        if not is_ready(cfg):
            msg.set("Paste the key for the AI you picked.")
            return
        save(cfg)
        win.destroy()
        on_save(cfg)

    ttk.Button(win, text="Save", command=do_save).pack(pady=(0, 10))
    win.grab_set()
    return win
