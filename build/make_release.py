"""Build an in-app update: releases/app-<version>.zip + update.json for the GitHub repo.

Usage: python make_release.py <repo_root> <owner/repo> "What's new"
Reads the version from assistant/version.py. Commit + push the repo afterwards.
"""
import hashlib, json, os, re, sys, zipfile
from pathlib import Path

src = Path(__file__).resolve().parent.parent
repo, slug, notes = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
ver = re.search(r'APP_VERSION = "([\d.]+)"', (src / "assistant/version.py").read_text()).group(1)
rt = int(re.search(r"RUNTIME_VERSION = (\d+)", (src / "assistant/version.py").read_text()).group(1))
(repo / "releases").mkdir(parents=True, exist_ok=True)
out = repo / "releases" / f"app-{ver}.zip"
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for p in sorted((src / "assistant").rglob("*.py")):
        z.write(p, p.relative_to(src).as_posix())
raw = f"https://raw.githubusercontent.com/{slug}/main"
(repo / "update.json").write_text(json.dumps({
    "version": ver, "notes": notes, "url": f"{raw}/releases/app-{ver}.zip",
    "sha256": hashlib.sha256(out.read_bytes()).hexdigest(), "min_runtime": rt,
    "download_page": f"https://github.com/{slug}/releases/latest"}, indent=1))
print("built", out)
