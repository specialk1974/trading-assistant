"""Screenshot of the trading window (Windows)."""
from __future__ import annotations

import io
import sys

MAX_SIDE = 1400  # downscale big screens: cheaper and within model limits


def foreground_rect():
    """(left, top, right, bottom) of the active window, or None."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    try:
        user32.SetProcessDPIAware()  # real pixel coordinates on scaled displays
    except Exception:
        pass
    hwnd = user32.GetForegroundWindow()
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    if is_ignored(buf.value):
        return None
    r = wintypes.RECT()
    if not hwnd or not user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return None
    if r.right - r.left < 200 or r.bottom - r.top < 150:
        return None
    return r.left, r.top, r.right, r.bottom


def grab(rect=None) -> bytes:
    """JPEG bytes of the given window rect, or of all screens if rect is None."""
    from PIL import ImageGrab
    img = ImageGrab.grab(all_screens=True).convert("RGB")
    if rect:
        # all_screens images start at the virtual-screen origin, which can be negative
        import ctypes
        ox = ctypes.windll.user32.GetSystemMetrics(76)  # SM_XVIRTUALSCREEN
        oy = ctypes.windll.user32.GetSystemMetrics(77)  # SM_YVIRTUALSCREEN
        l, t, r, b = rect
        box = (max(l - ox, 0), max(t - oy, 0), min(r - ox, img.width), min(b - oy, img.height))
        if box[2] - box[0] > 200 and box[3] - box[1] > 150:
            img = img.crop(box)
    scale = MAX_SIDE / max(img.size)
    if scale < 1:
        img = img.resize((int(img.width * scale), int(img.height * scale)))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    return buf.getvalue()


# Windows that are never a trading chart
IGNORE = ("trading assistant", "winrar", "7-zip", "winzip", "file explorer", "task manager",
          "program manager", "microsoft store", "notepad", "control panel", "windows security",
          "nvidia", "discord", "spotify", "steam")
IGNORE_EXACT = {"start", "search", "settings", "downloads", "documents", "desktop", "action center",
                "notification center", "windows input experience", "claude", ""}


def is_ignored(title: str) -> bool:
    t = title.lower().strip()
    return t in IGNORE_EXACT or any(k in t for k in IGNORE) or t.endswith(".zip") or ".zip - " in t


def _api():
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass
    return ctypes, wintypes, user32


def visible_windows():
    """Real, on-screen top-level windows, front-most first: [(hwnd, title, rect)].
    Skips minimised, hidden/cloaked (other virtual desktops, suspended apps) and tiny windows."""
    if sys.platform != "win32":
        return []
    ctypes, wintypes, user32 = _api()
    dwm = ctypes.windll.dwmapi
    out = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return True
        cloaked = ctypes.c_int(0)
        dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))  # DWMWA_CLOAKED
        if cloaked.value:
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if not n:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        r = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        if r.right - r.left >= 300 and r.bottom - r.top >= 200:
            out.append((hwnd, buf.value, (r.left, r.top, r.right, r.bottom)))
        return True

    user32.EnumWindows(each, 0)  # z-order: top-most first
    return out


def top_window():
    """The front-most real window that isn't ours or a utility like WinRAR: (rect, title)."""
    for hwnd, title, rect in visible_windows():
        if not is_ignored(title):
            return rect, title
    return None, ""


def find_window(keywords: list[str]):
    """Find the chosen app's window (even if minimised), bring it to the front and return
    (rect, title), or (None, "") if it isn't open. Windows only."""
    if sys.platform != "win32" or not keywords:
        return None, ""
    ctypes, wintypes, user32 = _api()
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                t = buf.value
                tl = t.lower()
                if not is_ignored(t) and any(k in tl for k in keywords):
                    found.append((hwnd, t))
        return True

    user32.EnumWindows(each, 0)
    if not found:
        return None, ""
    hwnd, title = found[0]
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    user32.SetForegroundWindow(hwnd)
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return (r.left, r.top, r.right, r.bottom), title
