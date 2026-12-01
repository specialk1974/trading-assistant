"""Make the app feel installed: icon, Start-menu/desktop shortcut, single instance."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

DATA = Path(os.environ.get("APPDATA", Path.home())) / "TradingAssistant"
ICO = DATA / "icon.ico"
SHOW_FLAG = DATA / "show.flag"
LOCK = DATA / "running.lock"
NAME = "Trading Assistant"


def make_icon() -> Path | None:
    """Draw the app icon (blue tile, white rising chart) once and save it as .ico."""
    if ICO.exists():
        return ICO
    try:
        from PIL import Image, ImageDraw
        s = 256
        img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((8, 8, s - 8, s - 8), radius=56, fill=(37, 99, 235, 255))
        pts = [(48, 182), (100, 128), (140, 156), (208, 76)]
        d.line(pts, fill=(255, 255, 255, 255), width=22, joint="curve")
        d.polygon([(208, 46), (224, 92), (178, 80)], fill=(255, 255, 255, 255))
        for x, y in pts[:-1]:
            d.ellipse((x - 14, y - 14, x + 14, y + 14), fill=(255, 255, 255, 255))
        DATA.mkdir(parents=True, exist_ok=True)
        img.save(ICO, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
        return ICO
    except Exception:
        return None


def _shortcut_targets():
    start = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    desktop = Path(os.environ.get("USERPROFILE", Path.home())) / "Desktop"
    return [p for p in (start / f"{NAME}.lnk", desktop / f"{NAME}.lnk") if p.parent.exists()]


def ensure_shortcuts():
    """Create/refresh Start-menu and desktop shortcuts that open the app directly."""
    if sys.platform != "win32":
        return
    target = Path(sys.executable)
    if target.name.lower() == "python.exe":
        target = target.with_name("pythonw.exe")  # no console window
    run_py = Path(sys.argv[0]).resolve()
    if not target.exists() or run_py.suffix != ".py":
        return
    stamp = DATA / "shortcut.txt"
    want = f"{target}|{run_py}"
    if stamp.exists() and stamp.read_text(encoding="utf-8") == want and all(p.exists() for p in _shortcut_targets()):
        return
    icon = make_icon()

    def q(p):  # PowerShell single-quoted string
        return "'" + str(p).replace("'", "''") + "'"

    lines = ["$s = New-Object -ComObject WScript.Shell"]
    for lnk in _shortcut_targets():
        lines += [f"$l = $s.CreateShortcut({q(lnk)})",
                  f"$l.TargetPath = {q(target)}",
                  f"$l.Arguments = {q(chr(34) + str(run_py) + chr(34))}",
                  f"$l.WorkingDirectory = {q(run_py.parent)}",
                  f"$l.Description = {q('Trading Assistant side panel')}"]
        if icon:
            lines.append(f"$l.IconLocation = {q(str(icon) + ',0')}")
        lines.append("$l.Save()")
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                        "-Command", "; ".join(lines)],
                       creationflags=0x08000000, timeout=30, capture_output=True)  # CREATE_NO_WINDOW
        DATA.mkdir(parents=True, exist_ok=True)
        stamp.write_text(want, encoding="utf-8")
    except Exception:
        pass


# ---------- single instance ----------
_lock_handle = None


def claim_single_instance() -> bool:
    """True if this is the only running copy. Otherwise asks the running copy to show itself."""
    global _lock_handle
    DATA.mkdir(parents=True, exist_ok=True)
    try:
        if sys.platform == "win32":
            import msvcrt
            _lock_handle = open(LOCK, "a+")
            msvcrt.locking(_lock_handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            _lock_handle = open(LOCK, "a+")
            fcntl.flock(_lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        SHOW_FLAG.unlink(missing_ok=True)
        return True
    except OSError:
        SHOW_FLAG.write_text("show", encoding="utf-8")
        return False


def show_requested() -> bool:
    if SHOW_FLAG.exists():
        SHOW_FLAG.unlink(missing_ok=True)
        return True
    return False


def release():
    """Let a freshly started copy (e.g. after an update) take over."""
    global _lock_handle
    if _lock_handle:
        try:
            _lock_handle.close()
        except OSError:
            pass
        _lock_handle = None
