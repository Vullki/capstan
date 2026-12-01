"""Is there a newer Capstan? (GitHub Releases), and the installer-build self-update."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.request

RELEASES = "https://api.github.com/repos/Vullki/capstan/releases/latest"
STORE_ID = "9PDMZQ06VL6B"


def _get_json(url: str, timeout: float = 10) -> dict:
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "capstan-cli"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def _fetch(url: str, timeout: float = 60) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "capstan-cli"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def newer(a: str, b: str) -> bool:
    """True when version a is newer than b (numeric, so 1.10.0 > 1.9.9)."""
    def parts(v):
        return tuple(int(x) for x in v.lstrip("v").split(".") if x.isdigit())
    return parts(a) > parts(b)


def latest(timeout: float = 10) -> dict:
    """{"version", "url", "setup": {"name", "url", "sha256"|None} | None} for the latest release."""
    r = _get_json(RELEASES, timeout)
    setup = next((a for a in r.get("assets", []) if a["name"].lower().endswith("-setup.exe")), None)
    digest = (setup or {}).get("digest") or ""
    return {"version": r["tag_name"].lstrip("v"), "url": r.get("html_url"),
            "setup": {"name": setup["name"], "url": setup["browser_download_url"],
                      "sha256": digest.split(":", 1)[1] if digest.startswith("sha256:") else None} if setup else None}


def download(setup: dict) -> str:
    """Fetch the Setup.exe into %TEMP% and check its SHA-256 against the release's digest.
    Raises ValueError("no_checksum" | "hash_mismatch") instead of keeping an unverified file."""
    if not setup or not setup.get("sha256"):
        raise ValueError("no_checksum")
    body = _fetch(setup["url"])
    if hashlib.sha256(body).hexdigest().lower() != setup["sha256"].lower():
        raise ValueError("hash_mismatch")
    path = os.path.join(tempfile.gettempdir(), setup["name"])
    with open(path, "wb") as f:
        f.write(body)
    return path


def run_setup(path: str) -> None:
    """Run the installer silently and detached (it replaces this very program)."""
    flags = 0x00000008 | 0x00000200 if sys.platform == "win32" else 0   # DETACHED_PROCESS | NEW_PROCESS_GROUP
    subprocess.Popen([path, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], creationflags=flags, close_fds=True)
