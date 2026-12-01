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

    def __init__(self, parent, text, max_width, bg, fill, fg, font, pad=(14, 9), radius=16):
        super().__init__(parent, bg=bg, highlightthickness=0, bd=0)
        f = tkfont.Font(font=font)
        px, py = pad
        inner = min(max_width - 2 * px, max(f.measure(line) for line in text.split("\n")) + 2)
        t = self.create_text(px, py, text=text, anchor="nw", width=inner, fill=fg, font=font)
        x1, y1, x2, y2 = self.bbox(t)
        w, h = x2 + px, y2 + py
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
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<Button-1>", lambda e: command())

    def _set_hover(self, on):
        self.hovered = on
        self._draw()

    def _draw(self):
        self.delete("all")
        w = max(self.winfo_width(), 60)
        fill, border = (self.colors[2], self.colors[3]) if self.hovered else (self.colors[0], self.colors[1])
        t = self.create_text(14, 9, text=self.text, anchor="nw", width=w - 28, fill=self.fg, font=self.font)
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
