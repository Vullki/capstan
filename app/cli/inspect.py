"""Inspect commands: status, machine, version, library, rm, settings, login/logout/whoami, doctor, help."""
from __future__ import annotations

import getpass
import glob
import json
import os
import shutil
import sys
import threading
import urllib.request

from cli import render
from cli.main import (COMMANDS, EXIT_CODES, FAILED, GROUPS, HF_REFUSED, NOT_FOUND, USAGE, CliError, arg,
                      command, describe)
from core import account, machine, service, store
from version import VERSION, install_kind

gb = render.gb
STDIN_WAIT = 5.0      # seconds `login` waits for a piped token before trying HF_TOKEN


# ── helpers other commands use too ────────────────────────────────────
def owner_role(strict: bool = False) -> str | None:
    """"window", "cli", None (nobody owns the queue) or "unreachable".
    strict=True: an owner we can't talk to (hung, re-keyed, other version) is an error with its
    real reason, because acting without it would mean a second writer on queue.json."""
    try:
        r = service.request("ping", timeout=3)
    except service.ServiceError as e:
        if strict:
            raise CliError(FAILED, e.code, e.message)
        return "unreachable"
    return r.get("role") if r else None


def queue_jobs() -> list[dict]:
    """The queue as the owner sees it, or from queue.json when nobody owns it."""
    try:
        r = service.request("queue", timeout=5)
    except service.ServiceError:
        r = None
    return r["jobs"] if r and "jobs" in r else store.load_queue()


def with_timeout(fn, seconds: float, default=None):
    box = {}
    t = threading.Thread(target=lambda: box.setdefault("v", fn()), daemon=True)
    t.start()
    t.join(seconds)
    return box.get("v", default)


def _counts(jobs):
    c = {"queued": 0, "running": 0, "paused": 0, "error": 0, "done": 0}
    for j in jobs:
        st = "running" if j["state"] == "verifying" else j["state"]
        c[st] = c.get(st, 0) + 1
    return c


def _machine_line(m) -> str:
    g = m.get("gpu")
    gpu = f"{g['name']} · {gb(g['free'])} VRAM free of {gb(g['total'])}" if g else "no NVIDIA GPU seen"
    return f"{gpu} · RAM {gb(m['ram']['available'])} free of {gb(m['ram']['total'])}"


# ── bare `capstan` ────────────────────────────────────────────────────
def summary(out):
    role = owner_role()
    jobs = queue_jobs()
    c = _counts(jobs)
    m = machine.snapshot()
    data = {"version": VERSION, "install_kind": install_kind(), "window_running": role == "window",
            "queue": c, "machine": m, "commands": [n for _, names in GROUPS for n in names if n in COMMANDS]}

    def human(d):
        lines = [f"CΛPSTΛN {VERSION} · {_machine_line(m)}",
                 f"Window {'open' if role == 'window' else 'closed'} · queue: {c['running']} running, "
                 f"{c['queued']} queued, {c['paused']} paused, {c['error']} failed", ""]
        for group, names in GROUPS:
            names = [n for n in names if n in COMMANDS]
            if not names:
                continue
            lines.append(group)
            lines += [f"  {n:<10} {COMMANDS[n]['help']}" for n in names]
        lines += ["", "Add --json to any command for machine-readable output.  capstan help <command> for details."]
        return "\n".join(lines)
    out.data(data, human)


@command("status", "What Capstan is doing: version, window, queue, account, folders")
def status(ns, out):
    role = owner_role()
    jobs = queue_jobs()
    s = store.settings()
    data = {"version": VERSION, "install_kind": install_kind(), "window_running": role == "window",
            "queue_owner": role, "queue": _counts(jobs),
            "hf_user": with_timeout(account.whoami, 5), "data_dir": store.DATA_DIR,
            "download_root": s["download_root"]}

    def human(d):
        q = d["queue"]
        return render.table([
            ["Version", f"{d['version']} ({d['install_kind']})"],
            ["Window", "open" if d["window_running"] else "closed"],
            ["Queue", f"{q['running']} running · {q['queued']} queued · {q['paused']} paused · {q['error']} failed · {q['done']} done"],
            ["Hugging Face", d["hf_user"] or "not logged in"],
            ["Downloads to", d["download_root"]],
            ["Data folder", d["data_dir"]]])
    out.data(data, human)


@command("machine", "GPU, VRAM, RAM and drives right now, and which app holds VRAM")
def machine_cmd(ns, out):
    m = machine.snapshot()

    def human(m):
        g = m["gpu"]
        rows = [["GPU", f"{g['name']} · {gb(g['free'])} free of {gb(g['total'])}" if g else "no NVIDIA GPU seen"]]
        if g and g.get("users"):
            rows.append(["VRAM held by", ", ".join(f"{u['name']} ({gb(u['bytes'])})" if u.get("bytes") else u["name"]
                                                   for u in g["users"])])
        rows.append(["RAM", f"{gb(m['ram']['available'])} free of {gb(m['ram']['total'])}"])
        rows += [[d["drive"], f"{gb(d['free'])} free of {gb(d['total'])}"] for d in m["drives"]]
        return render.table(rows)
    out.data(m, human)


@command("version", "Capstan's version and how it was installed (store, installer, source)")
def version_cmd(ns, out):
    out.data({"version": VERSION, "install_kind": install_kind()},
             lambda d: f"Capstan {d['version']} ({d['install_kind']})")


# ── library ───────────────────────────────────────────────────────────
@command("library", "Models on disk, as the window's Library sees them")
def library(ns, out):
    models = store.scan_library()

    def human(d):
        if not d["models"]:
            return f"No models yet in {store.settings()['download_root']}."
        return render.table([[m["name"], gb(m["size"]), m.get("repo_id") or "", m["folder"]] for m in d["models"]],
                            ["FILE", "SIZE", "FROM", "FOLDER"])
    out.data({"models": models}, human)


@command("rm", "Move a model file to the Recycle Bin (recoverable). Needs --yes",
         arg("path", help="The model file to remove (see capstan library)"),
         arg("--yes", action="store_true", help="Really move it to the Recycle Bin"),
         description="Move a model file to the Recycle Bin, the same as Delete in the window's Library.\n"
                     "Only model files (.gguf, .safetensors, .bin, .onnx, .pt, .pth). Nothing is deleted permanently.")
def rm(ns, out):
    path = os.path.abspath(ns.path)
    if not os.path.isfile(path):
        raise CliError(NOT_FOUND, "not_found", f"No such file: {path}")
    if not path.lower().endswith(store._MODEL_EXT):
        raise CliError(USAGE, "not_a_model", f"{path} isn't a model file; capstan rm only removes models.")
    if not ns.yes:
        raise CliError(USAGE, "needs_yes", f"Add --yes to move {path} to the Recycle Bin.")
    refusal = store.recycle_refusal(path)
    if refusal:
        raise CliError(FAILED, "no_recycle_bin", refusal + " Nothing was deleted; remove it in Explorer if you mean to.")
    if not store.recycle(path):
        raise CliError(FAILED, "recycle_failed", f"Windows didn't move {path} to the Recycle Bin (in use?).")
    store.forget(path)
    out.data({"recycled": True, "path": path}, lambda d: f"Moved to the Recycle Bin: {d['path']}")


# ── settings ──────────────────────────────────────────────────────────
def _bool(v: str) -> bool:
    t = v.strip().lower()
    if t in ("true", "1", "yes", "on"):
        return True
    if t in ("false", "0", "no", "off"):
        return False
    raise ValueError("true or false")


def _int_range(lo, hi):
    def parse(v):
        n = int(v)
        if not lo <= n <= hi:
            raise ValueError(f"a number from {lo} to {hi}")
        return n
    return parse


def _choice(options):
    def parse(v):
        if v not in options:
            raise ValueError("one of " + ", ".join(options))
        return v
    return parse


def _path(v):
    if not os.path.isabs(v):
        raise ValueError("a full path, like D:\\Models")
    return v


def _roots(v):
    return [_path(p.strip()) for p in v.split(";") if p.strip()]


def _validators():
    from core import hub, modeltype
    return {"download_root": (_path, "a full path"), "extra_roots": (_roots, "full paths separated by ;"),
            "concurrency": (_int_range(1, 4), "1 to 4"), "verify": (_bool, "true or false"),
            "context": (_int_range(512, 1048576), "512 to 1048576"),
            "judge": (_choice(["free", "total"]), "free or total"),
            "kv_type": (_choice(list(store.KV_BYTES)), ", ".join(store.KV_BYTES)),
            "gguf_only": (_bool, "true or false"), "sort": (_choice(list(hub.SORTS)), ", ".join(hub.SORTS)),
            "type_filter": (_choice(["all", *modeltype.BUCKETS]), "all, " + ", ".join(modeltype.BUCKETS))}


@command("settings", "Show or change Capstan's settings (the same ones as the window)",
         arg("action", nargs="?", choices=["get", "set"], help="get <key> or set <key> <value>; nothing shows all"),
         arg("key", nargs="?", help="Setting name"),
         arg("value", nargs="?", help="New value (extra_roots: paths separated by ;)"))
def settings_cmd(ns, out):
    s = store.settings()
    if not ns.action:
        out.data(s, lambda d: render.table([[k, json.dumps(v, ensure_ascii=False) if isinstance(v, (list, bool)) else v]
                                            for k, v in d.items()]))
        return
    if ns.key not in store.DEFAULT_SETTINGS:
        raise CliError(USAGE, "unknown_setting", f"No setting {ns.key!r}.", choices=list(store.DEFAULT_SETTINGS))
    if ns.action == "get":
        out.data({ns.key: s[ns.key]}, lambda d: str(d[ns.key]))
        return
    if ns.value is None:
        raise CliError(USAGE, "usage", f"capstan settings set {ns.key} <value>")
    parse, expect = _validators()[ns.key]
    try:
        value = parse(ns.value)
    except ValueError:
        raise CliError(USAGE, "bad_value", f"{ns.key} must be {expect}.")
    s = store.update_settings({ns.key: value})
    out.data({ns.key: s[ns.key]}, lambda d: f"{ns.key} = {d[ns.key]}")


# ── Hugging Face account ──────────────────────────────────────────────
@command("login", "Save a Hugging Face token (read from stdin or HF_TOKEN, never an argument)",
         description="Save a Hugging Face token for gated models, the same as Settings in the window.\n"
                     "Pipe it in:  Get-Content token.txt | capstan login\n"
                     "or set HF_TOKEN. In a terminal it asks without echoing. The token is never printed.")
def login(ns, out):
    stdin = sys.stdin
    try:
        tty = bool(stdin) and stdin.isatty()
    except (AttributeError, ValueError, OSError):
        tty = False
    token = ""
    if stdin is not None and not tty:
        # A pipe that never closes (some agent harnesses) must not hang us: wait a little, then move on.
        token = (with_timeout(stdin.readline, STDIN_WAIT, "") or "").strip()
    if not token:
        token = os.environ.get("HF_TOKEN", "").strip()
    if not token and tty:
        token = getpass.getpass("Hugging Face token (hidden): ").strip()
    if not token:
        raise CliError(USAGE, "no_token", "No token: pipe it in (… | capstan login) or set HF_TOKEN.")
    r = account.login(token)
    if r.get("error"):
        raise CliError(HF_REFUSED, "hf_refused", r["error"])
    out.data({"user": r["user"]}, lambda d: f"Logged in to Hugging Face as {d['user']}.")


@command("logout", "Forget the saved Hugging Face token (other tools' named tokens stay)")
def logout(ns, out):
    r = account.logout()
    out.data({"user": r.get("user")}, lambda d: "Logged out." if not d["user"]
             else f"Saved token removed, but HF_TOKEN still logs you in as {d['user']}.")


@command("whoami", "Which Hugging Face account Capstan uses")
def whoami(ns, out):
    out.data({"user": with_timeout(account.whoami, 10)}, lambda d: d["user"] or "Not logged in.")


# ── doctor ────────────────────────────────────────────────────────────
def _hub_reachable() -> tuple[bool, str]:
    try:
        with urllib.request.urlopen("https://huggingface.co/api/models?limit=1", timeout=5) as r:
            return r.status == 200, f"HTTP {r.status}"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"[:200]


def _webview2() -> tuple[bool, str]:
    if sys.platform != "win32":
        return False, "Windows only"
    import winreg
    guid = r"{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    for hive, path in ((winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{guid}"),
                       (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{guid}"),
                       (winreg.HKEY_CURRENT_USER, rf"Software\Microsoft\EdgeUpdate\Clients\{guid}")):
        try:
            with winreg.OpenKey(hive, path) as k:
                v = winreg.QueryValueEx(k, "pv")[0]
                if v and v != "0.0.0.0":
                    return True, f"WebView2 {v}"
        except OSError:
            continue
    return False, "Microsoft Edge WebView2 Runtime not found: the window needs it (the CLI doesn't)"


def _builds() -> str:
    local = os.environ.get("LOCALAPPDATA", "")
    store_pkg = bool(glob.glob(os.path.join(local, "Packages", "*CapstanbyVULLKI*")))
    installer = os.path.isfile(os.path.join(local, "Programs", "Capstan", "Capstan.exe"))
    which = shutil.which("capstan")
    found = [n for n, yes in (("Microsoft Store", store_pkg), ("installer", installer)) if yes]
    msg = ("installed: " + " and ".join(found)) if found else "no installed build found (running from source?)"
    if len(found) == 2:
        msg += ". Both keep separate data and queues"
    return msg + f"; `capstan` runs {which or 'nothing on PATH'}"


@command("doctor", "Check that Capstan can work here, and show where every file lives")
def doctor(ns, out):
    checks = []

    def add(name, ok, detail, level="fail"):
        checks.append({"name": name, "ok": bool(ok), "level": level, "detail": detail})

    g = machine.gpu()
    add("gpu", g, g["name"] if g else "No NVIDIA GPU seen: fit lights need one; search and downloads still work", "warn")
    add("webview2", *_webview2(), level="warn")
    try:
        probe = os.path.join(store.DATA_DIR, ".doctor")
        with open(probe, "w") as f:
            f.write("ok")
        os.remove(probe)
        add("data_dir_writable", True, store.DATA_DIR)
    except OSError as e:
        add("data_dir_writable", False, f"{store.DATA_DIR}: {e}")
    add("hub_reachable", *_hub_reachable())
    user = with_timeout(account.whoami, 10)
    add("token", True, f"logged in as {user}" if user else "not logged in (only needed for gated models)", "info")
    try:
        r = service.request("ping", timeout=3)
        add("pipe", True, f"{r['role']} owns the queue ({r['version']})" if r else "no window open; the CLI will open one when needed")
    except service.ServiceError as e:
        add("pipe", False, e.message)
    add("builds", True, _builds(), "info")
    d = store.DATA_DIR
    paths = {"data_dir": d, "settings": os.path.join(d, "settings.json"), "queue": os.path.join(d, "queue.json"),
             "history": os.path.join(d, "history.json"), "header_cache": os.path.join(d, "headers.json"),
             "cli_key": service.key_path(), "download_root": store.settings()["download_root"],
             "executable": sys.executable, "install_kind": install_kind(), "pipe": service.pipe_name()}
    failed = any(not c["ok"] and c["level"] == "fail" for c in checks)

    def human(dd):
        mark = {True: "ok  ", False: "FAIL"}
        rows = [[mark[c["ok"]] if c["ok"] or c["level"] == "fail" else "warn", c["name"], c["detail"]] for c in dd["checks"]]
        return render.table(rows) + "\n\n" + render.table([[k, v] for k, v in dd["paths"].items()])
    out.data({"ok": not failed, "checks": checks, "paths": paths}, human)
    return FAILED if failed else 0


# ── help ──────────────────────────────────────────────────────────────
@command("help", "Help for capstan or one command", arg("topic", nargs="?", help="A command name"))
def help_cmd(ns, out):
    if not ns.topic:
        return summary(out)
    sp = ns._subs.get(ns.topic)
    if not sp:
        raise CliError(USAGE, "unknown_command", f"No command {ns.topic!r}.", choices=sorted(ns._subs))
    out.data({"command": ns.topic, "help": sp.format_help()}, lambda d: d["help"].rstrip())


@command("commands", "Every command and option as data, for scripts and AI agents (use with --json)")
def commands_cmd(ns, out):
    data = {"commands": describe(ns._subs), "exit_codes": {str(k): v for k, v in EXIT_CODES.items()}}
    out.data(data, lambda d: "\n".join(f"{c['name']:<10} {c['help']}" for c in d["commands"]))
