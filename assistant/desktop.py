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
APP_ID = "TradingAssistant.SidePanel"  # Windows uses this to group the window with its pinned icon

SET_ID_CS = r"""
using System; using System.Runtime.InteropServices;
[StructLayout(LayoutKind.Sequential, Pack = 4)] public struct PKey { public Guid fmtid; public uint pid; }
[StructLayout(LayoutKind.Explicit, Size = 24)] public struct PVar { [FieldOffset(0)] public ushort vt; [FieldOffset(8)] public IntPtr p; }
[ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface IPStore { void GetCount(out uint c); void GetAt(uint i, out PKey k); void GetValue(ref PKey k, out PVar v);
  void SetValue(ref PKey k, ref PVar v); void Commit(); }
public static class LnkId {
  [DllImport("shell32.dll", CharSet = CharSet.Unicode, PreserveSig = false)]
  static extern void SHGetPropertyStoreFromParsingName(string path, IntPtr pbc, int flags, ref Guid iid,
    [MarshalAs(UnmanagedType.Interface)] out IPStore ps);
  public static void Set(string path, string id) {
    Guid iid = new Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"); IPStore ps;
    SHGetPropertyStoreFromParsingName(path, IntPtr.Zero, 2, ref iid, out ps);
    PKey k = new PKey(); k.fmtid = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"); k.pid = 5;
    PVar v = new PVar(); v.vt = 31; v.p = Marshal.StringToCoTaskMemUni(id);
    try { ps.SetValue(ref k, ref v); ps.Commit(); } finally { Marshal.FreeCoTaskMem(v.p); Marshal.ReleaseComObject(ps); }
  }
}
"""


def set_process_app_id():
    """Give the app its own taskbar identity, so it shows its own icon instead of Python's."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        except Exception:
            pass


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


def logo_png(size: int = 22) -> Path | None:
    """Small PNG of the logo for the panel header."""
    out = DATA / f"logo{size}.png"
    if out.exists():
        return out
    ico = make_icon()
    if not ico:
        return None
    try:
        from PIL import Image
        Image.open(ico).resize((size, size)).save(out)
        return out
    except Exception:
        return None


def _shortcut_targets():
    start = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    desktop = Path(os.environ.get("USERPROFILE", Path.home())) / "Desktop"
    pinned = (Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Internet Explorer" / "Quick Launch"
              / "User Pinned" / "TaskBar" / f"{NAME}.lnk")
    out = [p for p in (start / f"{NAME}.lnk", desktop / f"{NAME}.lnk") if p.parent.exists()]
    return out + ([pinned] if pinned.exists() else [])  # repoint an old taskbar pin too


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
    want = f"{target}|{run_py}|{APP_ID}|3"
    if stamp.exists() and stamp.read_text(encoding="utf-8") == want and all(p.exists() for p in _shortcut_targets()):
        return
    icon = make_icon()

    def q(p):  # PowerShell single-quoted string
        return "'" + str(p).replace("'", "''") + "'"

    lines = ["try { Add-Type -TypeDefinition " + q(SET_ID_CS) + " } catch { }",
             "$s = New-Object -ComObject WScript.Shell"]
    for lnk in _shortcut_targets():
        lines += [f"$l = $s.CreateShortcut({q(lnk)})",
                  f"$l.TargetPath = {q(target)}",
                  f"$l.Arguments = {q(chr(34) + str(run_py) + chr(34))}",
                  f"$l.WorkingDirectory = {q(run_py.parent)}",
                  f"$l.Description = {q('Trading Assistant side panel')}"]
        if icon:
            lines.append(f"$l.IconLocation = {q(str(icon) + ',0')}")
        lines.append("$l.Save()")
        lines.append(f"try {{ [LnkId]::Set({q(lnk)}, {q(APP_ID)}) }} catch {{ }}")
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
