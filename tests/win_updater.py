"""Pretend to be an old 1.10.0 install: check for updates, install, and confirm run.py picks it."""
import os, sys, tempfile, pathlib
from assistant import updater
updater.APP_VERSION = "1.10.0"
m = updater.check()
print("manifest:", m and {k: m[k] for k in ("version", "url", "sha256")})
assert m and m["version"] >= "2", "no update offered"
path = updater.install(m)
print("installed to:", path)
cur = (updater.UPDATES / "current.txt").read_text()
print("current.txt:", cur)
old = pathlib.Path(tempfile.mkdtemp()) / "app"
(old / "assistant").mkdir(parents=True)
(old / "assistant" / "version.py").write_text('APP_VERSION = "1.10.0"\n')
src = (pathlib.Path(os.environ["TA_APP"]) / "run.py").read_text().split("upd = update_folder()")[0]
ns = {"__file__": str(old / "run.py"), "__name__": "runcheck"}
exec(src, ns)
chosen = ns["update_folder"]()
print("run.py would start:", chosen)
v = (chosen / "assistant" / "version.py").read_text() if chosen else ""
print("PASS" if chosen and m["version"] in v else "FAIL", "updater end to end")
