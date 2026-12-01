"""Rounded, softer widgets for the panel (plain Tk can't round corners, so these draw on a Canvas)."""
from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont


def round_rect(cv: tk.Canvas, x1, y1, x2, y2, r=14, **kw):
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2,
           x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return cv.create_polygon(pts, smooth=True, splinesteps=24, **kw)


class Bubble(tk.Canvas):
    """A rounded chat bubble with wrapped text (used for the trader's own messages)."""

    def __init__(self, parent, text, max_width, bg, fill, fg, font, pad=(14, 9), radius=16, gradient=None):
        super().__init__(parent, bg=bg, highlightthickness=0, bd=0)
        f = tkfont.Font(font=font)
        px, py = pad
        inner = min(max_width - 2 * px, max(f.measure(line) for line in text.split("\n")) + 2)
        t = self.create_text(px, py, text=text, anchor="nw", width=inner, fill=fg, font=font)
        x1, y1, x2, y2 = self.bbox(t)
        w, h = x2 + px, y2 + py
        if gradient:
            gradient_round_rect(self, 0, 0, w, h, radius, gradient)
        else:
            round_rect(self, 0, 0, w, h, radius, fill=fill, outline=fill)
        self.tag_raise(t)
        self.config(width=w + 1, height=h + 1)


class Pill(tk.Canvas):
    """A rounded, clickable suggestion chip that fills the width it's given."""

    def __init__(self, parent, text, command, bg, fill, hover, border, hover_border, fg, font, radius=14):
        super().__init__(parent, bg=bg, highlightthickness=0, bd=0, height=36, cursor="hand2")
        self.text, self.font, self.fg, self.radius = text, font, fg, radius
        self.colors = (fill, border, hover, hover_border)
        self.hovered = False
        self.selected = False
        self.sel_colors = None
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<Button-1>", lambda e: command())

    def _set_hover(self, on):
        self.hovered = on
        self._draw()

    def set_selected(self, on, fill="#1e3a8a", border="#60a5fa"):
        self.selected, self.sel_colors = on, (fill, border)
        self._draw()

    def _draw(self):
        self.delete("all")
        w = max(self.winfo_width(), 60)
        fill, border = (self.colors[2], self.colors[3]) if self.hovered else (self.colors[0], self.colors[1])
        if self.selected and self.sel_colors:
            fill, border = self.sel_colors
        label = ("✓  " + self.text) if self.selected else self.text
        t = self.create_text(14, 9, text=label, anchor="nw", width=w - 28, fill=self.fg, font=self.font)
        h = self.bbox(t)[3] + 9
        round_rect(self, 1, 1, w - 1, h - 1, self.radius, fill=fill, outline=border)
        self.tag_raise(t)
        if int(self["height"]) != h:
            self.config(height=h)


class RoundButton(tk.Canvas):
    """A circular icon button (used for Send)."""

    def __init__(self, parent, text, command, bg, fill, hover, fg, size=34, font=("Segoe UI", 12, "bold")):
        super().__init__(parent, bg=bg, highlightthickness=0, bd=0, width=size, height=size, cursor="hand2")
        self.fill, self.hover, self.enabled = fill, hover, True
        self.dot = self.create_oval(1, 1, size - 1, size - 1, fill=fill, outline=fill)
        self.create_text(size / 2, size / 2 - 1, text=text, fill=fg, font=font)
        self.bind("<Enter>", lambda e: self.enabled and self.itemconfig(self.dot, fill=hover, outline=hover))
        self.bind("<Leave>", lambda e: self.itemconfig(self.dot, fill=self._base(), outline=self._base()))
        self.bind("<Button-1>", lambda e: self.enabled and command())

    def _base(self):
        return self.fill if self.enabled else "#33405a"

    def config_state(self, enabled: bool):
        self.enabled = enabled
        self.itemconfig(self.dot, fill=self._base(), outline=self._base())


class RoundBox(tk.Canvas):
    """A rounded background that hosts a child widget (used for the message box)."""

    def __init__(self, parent, bg, fill, border, focus_border, radius=18, height=58):
        super().__init__(parent, bg=bg, highlightthickness=0, bd=0, height=height)
        self.fill, self.border, self.focus_border, self.radius = fill, border, focus_border, radius
        self.focused = False
        self.child_id = None
        self.right_id = None
        self.bind("<Configure>", lambda e: self._layout())

    def host(self, child, right=None):
        self.child_id = self.create_window(0, 0, window=child, anchor="nw")
        if right is not None:
            self.right_id = self.create_window(0, 0, window=right, anchor="e")
        self._layout()

    def set_focus(self, on):
        self.focused = on
        self._layout()

    def _layout(self):
        w, h = max(self.winfo_width(), 100), max(self.winfo_height(), 40)
        self.delete("bg")
        round_rect(self, 1, 1, w - 1, h - 1, self.radius, fill=self.fill,
                   outline=self.focus_border if self.focused else self.border, tags="bg")
        self.tag_lower("bg")
        right_w = 46 if self.right_id else 0
        if self.child_id:
            self.coords(self.child_id, 12, 8)
            self.itemconfig(self.child_id, width=w - 24 - right_w, height=h - 16)
        if self.right_id:
            self.coords(self.right_id, w - 10, h / 2)


# ---------- 2.0: gradients, avatars, AI message cards ----------

def _rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def mix(c1, c2, t):
    a, b = _rgb(c1), _rgb(c2)
    return "#%02x%02x%02x" % tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def gradient_round_rect(cv: tk.Canvas, x1, y1, x2, y2, r, colors, tags="grad", step=2):
    """Left-to-right gradient through `colors`, clipped to a rounded rectangle (drawn as thin columns)."""
    import math
    w, h = x2 - x1, y2 - y1
    r = max(0, min(r, w / 2, h / 2))
    n = len(colors) - 1
    for i in range(0, int(w) + 1, step):
        t = i / max(w, 1)
        seg = min(int(t * n), n - 1) if n else 0
        col = mix(colors[seg], colors[seg + 1], t * n - seg) if n else colors[0]
        dx = min(i, w - i)
        inset = r - math.sqrt(max(r * r - (r - dx) ** 2, 0)) if dx < r else 0
        cv.create_rectangle(x1 + i, y1 + inset, x1 + i + step, y2 - inset, fill=col, outline="", tags=tags)


def forward_wheel(widget, target):
    """Make the mouse wheel over an embedded widget scroll the chat instead."""
    def on_wheel(e):
        if getattr(e, "num", 0) == 4:
            target.yview_scroll(-3, "units")
        elif getattr(e, "num", 0) == 5:
            target.yview_scroll(3, "units")
        else:
            target.yview_scroll(int(-e.delta / 40), "units")
        return "break"
    for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
        widget.bind(seq, on_wheel)


class Avatar(tk.Canvas):
    """A round avatar: gradient circle with the logo (AI) or initials (trader)."""

    def __init__(self, parent, bg, colors, size=30, image=None, text="", fg="#ffffff",
                 font=("Segoe UI", 10, "bold"), command=None):
        super().__init__(parent, bg=bg, highlightthickness=0, bd=0, width=size, height=size,
                         cursor="hand2" if command else "")
        steps = 10
        for i in range(steps):  # concentric rings fake a soft radial gradient
            pad = i * size / (2.6 * steps)
            c = mix(colors[0], colors[-1], i / steps)
            self.create_oval(pad, pad, size - pad, size - pad, fill=c, outline=c)
        if image is not None:
            self.create_image(size / 2, size / 2, image=image)
        else:
            self.create_text(size / 2, size / 2, text=text, fill=fg, font=font)
        if command:
            self.bind("<Button-1>", lambda e: command())


class AICard(tk.Frame):
    """The AI's message: avatar on the left and a rounded card holding a Text widget
    (so replies can stream in and keep their coloured highlights)."""

    def __init__(self, parent, chat, width, bg, fill, border, avatar_colors, logo=None, style=None,
                 font=("Segoe UI", 10)):
        super().__init__(parent, bg=bg)
        self.chat, self.fill, self.border = chat, fill, border
        self.av = Avatar(self, bg, avatar_colors, size=30, image=logo, text="✦", font=("Segoe UI", 11, "bold"))
        self.av.pack(side="left", anchor="n", padx=(0, 8), pady=(2, 0))
        self.cv = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.cv.pack(side="left", anchor="n")
        self.t = tk.Text(self.cv, wrap="word", font=font, bg=fill, fg="#e6e9f0", relief="flat", bd=0,
                         highlightthickness=0, padx=0, pady=0, cursor="arrow", spacing1=1, spacing3=2,
                         selectbackground="#3b82f6", insertwidth=0)
        if style:
            style(self.t)
        self.win = self.cv.create_window(14, 10, window=self.t, anchor="nw")
        self.width = width
        self._pending = None
        for w in (self, self.av, self.cv, self.t):
            forward_wheel(w, chat)
        self.t.bind("<Key>", lambda e: None if (e.state & 0x4 and e.keysym.lower() in ("c", "a")) else "break")
        self.set_width(width)

    def set_width(self, width):
        self.width = max(int(width), 180)
        self.refresh()

    def insert(self, text, tags=("ai",)):
        self.t.insert("end", text, tags)
        self.refresh_soon()

    def refresh_soon(self):
        if not self._pending:
            self._pending = self.after_idle(self.refresh)

    def refresh(self):
        self._pending = None
        inner = self.width - 28
        self.cv.itemconfig(self.win, width=inner)
        self.t.update_idletasks()
        try:
            px = self.t.count("1.0", "end", "update", "ypixels")
            px = px[0] if isinstance(px, tuple) else px
        except tk.TclError:
            px = None
        h = max(int(px or 0), 18) + 6
        self.cv.itemconfig(self.win, height=h)
        self.cv.config(width=self.width, height=h + 20)
        self.cv.delete("bg")
        round_rect(self.cv, 1, 1, self.width - 1, h + 19, 16, fill=self.fill, outline=self.border, tags="bg")
        self.cv.tag_lower("bg")

    def text_only(self):
        return self.t.get("1.0", "end-1c")


class TypingCard(tk.Frame):
    """Avatar plus a small bubble with three bouncing dots while the AI thinks."""

    def __init__(self, parent, chat, bg, fill, border, dot, dot_hi, avatar_colors, logo=None):
        super().__init__(parent, bg=bg)
        Avatar(self, bg, avatar_colors, size=30, image=logo, text="✦", font=("Segoe UI", 11, "bold")).pack(side="left", anchor="n", padx=(0, 8))
        self.cv = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0, width=70, height=34)
        self.cv.pack(side="left")
        round_rect(self.cv, 1, 1, 69, 33, 16, fill=fill, outline=border)
        self.dots = [self.cv.create_oval(0, 0, 0, 0, fill=dot, outline="") for _ in range(3)]
        self.dot, self.dot_hi, self.frame = dot, dot_hi, 0
        forward_wheel(self, chat)
        forward_wheel(self.cv, chat)
        self._tick()

    def _tick(self):
        if not self.winfo_exists():
            return
        import math
        for i, d in enumerate(self.dots):
            ph = math.sin((self.frame - i * 4) / 4.0)
            y = 17 - max(ph, 0) * 4
            x = 22 + i * 13
            self.cv.coords(d, x - 3.5, y - 3.5, x + 3.5, y + 3.5)
            self.cv.itemconfig(d, fill=self.dot_hi if ph > 0.3 else self.dot)
        self.frame += 1
        self.after(45, self._tick)


class HeroCard(tk.Canvas):
    """The greeting banner at the top of a chat: gradient card with a big hello."""

    def __init__(self, parent, chat, bg, colors, title, subtitle, chips=(), font="Segoe UI"):
        super().__init__(parent, bg=bg, highlightthickness=0, bd=0, height=120)
        self.colors, self.title, self.subtitle, self.chips, self.font = colors, title, subtitle, chips, font
        self.bind("<Configure>", lambda e: self.draw())
        forward_wheel(self, chat)
        self._shine = 0.0

    def set_width(self, w):
        self.config(width=max(int(w), 200))
        self.draw()

    def draw(self):
        self.delete("all")
        w = max(int(self["width"]), 200)
        title = self.create_text(18, 16, text=self.title, anchor="nw", fill="#ffffff",
                                 font=(self.font, 17, "bold"), width=w - 40, tags="txt")
        sub = self.create_text(18, self.bbox(title)[3] + 6, text=self.subtitle, anchor="nw", fill="#dbe4ff",
                               font=(self.font, 11), width=w - 40, tags="txt")
        y = self.bbox(sub)[3] + 12
        h = y + (34 if self.chips else 6)
        gradient_round_rect(self, 0, 0, w, h, 18, self.colors)
        self.create_oval(w - 120, -60, w + 40, 100, outline=mix(self.colors[-1], "#ffffff", 0.18), width=2)
        self.create_oval(w - 80, 40, w + 10, 130, outline=mix(self.colors[-1], "#ffffff", 0.12), width=2)
        self.tag_raise("txt")
        x = 18
        for c in self.chips:
            t = self.create_text(x + 9, y + 12, text=c, anchor="w", fill="#ffffff", font=(self.font, 8, "bold"))
            x1, y1, x2, y2 = self.bbox(t)
            if x2 > w - 14:
                self.delete(t)
                break
            round_rect(self, x1 - 9, y1 - 4, x2 + 9, y2 + 4, 10, fill=mix(self.colors[0], "#000000", 0.25),
                       outline="")
            self.tag_raise(t)
            x = x2 + 16
        self.config(height=h + 2)
