"""Entry point used by Trading Assistant.exe.

Loads the newest app code: an installed update (from the in-app updater) if it is newer than
the bundled copy, otherwise the bundled copy. If an update fails to start, it is switched off
and the bundled copy runs. Crashes are logged so a windowless app never fails silently.
"""
import os
import re
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
UPDATES = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "TradingAssistant" / "updates"
LOG = Path(os.environ.get("APPDATA", Path.home())) / "TradingAssistant" / "error.log"


def version_of(folder: Path):
    try:
        text = (folder / "assistant" / "version.py").read_text(encoding="utf-8")
        return tuple(int(x) for x in re.search(r'APP_VERSION\s*=\s*"([\d.]+)"', text).group(1).split("."))
    except Exception:
        return (0,)


def update_folder():
    try:
        ver = (UPDATES / "current.txt").read_text(encoding="utf-8").strip()
        folder = UPDATES / ver
        if (folder / "assistant" / "__init__.py").exists() and version_of(folder) > version_of(HERE):
            return folder
    except OSError:
        pass
    return None


def show_error():
    LOG.parent.mkdir(parents=True, exist_ok=True)
    LOG.write_text(traceback.format_exc(), encoding="utf-8")
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, f"Trading Assistant hit an error.\n\nDetails saved to:\n{LOG}",
                                         "Trading Assistant", 0x10)
    except Exception:
        pass


def start(folder: Path):
    sys.path.insert(0, str(folder))
    from assistant.app import main
    return main


upd = update_folder()
try:
    main = start(upd or HERE)
except Exception:
    if upd is None:
        show_error()
        raise SystemExit(1)
    # the update is broken: switch it off and use the bundled copy (log why)
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        LOG.write_text("Update failed to start:\n" + traceback.format_exc(), encoding="utf-8")
    except OSError:
        pass
    try:
        (UPDATES / "current.txt").unlink()
    except OSError:
        pass
    sys.path.remove(str(upd))
    for name in [m for m in sys.modules if m == "assistant" or m.startswith("assistant.")]:
        del sys.modules[name]
    main = start(HERE)

try:
    main()
except Exception:
    show_error()
