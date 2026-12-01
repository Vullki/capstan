"""`capstan upgrade`: is there a newer Capstan, and how to get it."""
from __future__ import annotations

import time

from cli.main import FAILED, CliError, arg, command
from cli.models import hub_error
from core import service, upgrade
from version import VERSION, install_kind


@command("upgrade", "Check for a newer Capstan; --yes updates an installer build in place",
         arg("--yes", action="store_true", help="Installer build: download the new Setup, check its SHA-256, install it"),
         description="Check GitHub Releases for a newer Capstan.\n"
                     "Microsoft Store build: the Store updates it (or: winget upgrade).\n"
                     "Installer build: with --yes, downloads the new Setup.exe, checks its SHA-256 against the\n"
                     "release, pauses downloads and closes the window, then installs silently.")
def upgrade_cmd(ns, out):
    try:
        new = upgrade.latest()
    except Exception as e:
        err = hub_error(e)          # offline / GitHub unreachable -> exit 5, one line
        if err:
            raise CliError(err.code, "update_check_failed", err.message.replace("Hugging Face", "GitHub"))
        raise
    kind = install_kind()
    available = upgrade.newer(new["version"], VERSION)
    data = {"current": VERSION, "latest": new["version"], "update_available": available,
            "install_kind": kind, "release": new["url"]}
    if not available:
        data["how"] = "Capstan is up to date."
    elif kind == "store":
        data["how"] = (f"The Microsoft Store updates Capstan by itself. To update now: "
                       f"winget upgrade --id {upgrade.STORE_ID} --source msstore")
    elif kind == "source":
        data["how"] = "Running from source: git pull, then restart."
    elif not ns.yes:
        data["how"] = "Run capstan upgrade --yes to download, verify and install it."
    else:
        try:
            path = upgrade.download(new["setup"])
        except ValueError as e:
            msg = {"no_checksum": "The release has no SHA-256 for its installer, so it can't be verified. "
                                  "Download it from the release page instead.",
                   "hash_mismatch": "The downloaded installer doesn't match the release's SHA-256. Nothing was installed."}
            raise CliError(FAILED, str(e), msg.get(str(e), str(e)), release=new["url"])
        try:
            r = service.request("ping", timeout=3)
            if r and r.get("role") == "window":
                service.request("quit", timeout=10)      # pauses downloads, closes the window
                time.sleep(2)
        except service.ServiceError:
            pass
        upgrade.run_setup(path)
        data["how"] = f"Installing Capstan {new['version']} (silent). Run capstan version in a moment."
        data["installer"] = path

    def human(d):
        if not d["update_available"]:
            return f"Capstan {d['current']} is up to date."
        return f"Capstan {d['latest']} is out (you have {d['current']}).\n{d['how']}"
    out.data(data, human)
