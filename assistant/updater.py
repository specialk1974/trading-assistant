"""In-app updates: download newer app code from GitHub, no new exe needed.

update.json (in the GitHub repo):
  {"version": "1.4.0", "notes": "What's new", "url": "https://.../app-1.4.0.zip",
   "sha256": "<hex>", "min_runtime": 1}

Updates live in %LOCALAPPDATA%\\TradingAssistant\\updates\\<version>\\assistant\\...
and updates\\current.txt names the active one. run.py loads it, falling back to the
bundled copy if it fails to start.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

from .version import APP_VERSION, RUNTIME_VERSION, UPDATE_URL

UPDATES = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "TradingAssistant" / "updates"
UA = {"User-Agent": f"TradingAssistant/{APP_VERSION}", "Cache-Control": "no-cache"}


def vtuple(v: str):
    return tuple(int(x) for x in str(v).split(".") if x.isdigit())


def check(url: str = "") -> dict | None:
    """Return the manifest if a newer, compatible version exists, else None."""
    url = url or UPDATE_URL
    if not url:
        return None
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=10) as r:
        m = json.loads(r.read().decode("utf-8"))
    if vtuple(m.get("version", "0")) <= vtuple(APP_VERSION):
        return None
    m["needs_new_exe"] = int(m.get("min_runtime", 1)) > RUNTIME_VERSION
    return m


def install(manifest: dict) -> Path:
    """Download, verify and unpack an update. Returns its folder."""
    ver = manifest["version"]
    req = urllib.request.Request(manifest["url"], headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
    if hashlib.sha256(data).hexdigest() != manifest.get("sha256", "").lower():
        raise RuntimeError("The download didn't match its checksum, so it wasn't installed.")
    UPDATES.mkdir(parents=True, exist_ok=True)
    dest, tmp = UPDATES / ver, UPDATES / f"{ver}.partial"
    shutil.rmtree(tmp, ignore_errors=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for name in z.namelist():  # refuse paths that escape the folder
            if name.startswith(("/", "\\")) or ".." in Path(name).parts:
                raise RuntimeError("Bad file in update.")
        z.extractall(tmp)
    if not (tmp / "assistant" / "__init__.py").exists():
        raise RuntimeError("Update is missing the app code.")
    shutil.rmtree(dest, ignore_errors=True)
    tmp.rename(dest)
    (UPDATES / "current.txt").write_text(ver, encoding="utf-8")
    for old in UPDATES.iterdir():  # keep only the active update
        if old.is_dir() and old.name != ver:
            shutil.rmtree(old, ignore_errors=True)
    return dest


def restart():
    """Start a fresh copy of the app and exit this one."""
    from . import desktop
    desktop.release()
    run_py = Path(sys.argv[0]).resolve()
    flags = 0x00000008 if sys.platform == "win32" else 0  # DETACHED_PROCESS
    subprocess.Popen([sys.executable, str(run_py)], cwd=str(run_py.parent), creationflags=flags, close_fds=True)
    os._exit(0)
