"""Trading Assistant.

When started from the desktop / Start-menu shortcut (straight into pythonw.exe, without the
.exe launcher), set up the paths the bundled Python needs before tkinter is imported.
"""
import os
import sys

if sys.platform == "win32":
    _lib = os.path.join(sys.prefix, "Library")
    if os.path.isdir(_lib):
        os.environ.setdefault("TCL_LIBRARY", os.path.join(_lib, "lib", "tcl8.6"))
        os.environ.setdefault("TK_LIBRARY", os.path.join(_lib, "lib", "tk8.6"))
        _bin = os.path.join(_lib, "bin")
        if _bin.lower() not in os.environ.get("PATH", "").lower():
            os.environ["PATH"] = os.pathsep.join([sys.prefix, _bin, os.path.join(sys.prefix, "DLLs"),
                                                  os.environ.get("PATH", "")])
        try:
            os.add_dll_directory(_bin)
        except (AttributeError, OSError):
            pass
