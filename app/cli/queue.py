"""Download and queue commands. The window owns the queue (opened minimized when needed);
`--here` makes this terminal the owner instead."""
from __future__ import annotations

import os
import subprocess
import sys
import time

from cli import render, session
from cli.inspect import owner_role, queue_jobs
from cli.main import FAILED, NOT_FOUND, USAGE, WONT_FIT, CliError, arg, command
from cli.models import call_hub, raise_for
from core import check, machine, service, store
from core.downloads import Queue

gb = render.gb
WINDOW_WAIT = 20.0     # seconds to wait for a freshly opened window to answer on the pipe
POLL = 0.25
_DETACHED = 0x00000008 | 0x00000200       # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP


def launch_window(minimized: bool, open_target: str | None = None, view: str | None = None) -> None:
    """Start the Capstan window as its own process (it outlives this terminal)."""
    if getattr(sys, "frozen", False):
        cmd = [os.path.join(os.path.dirname(sys.executable), "Capstan.exe")]
    else:
        pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        cmd = [pyw if os.path.exists(pyw) else sys.executable, os.path.join(here, "main.py")]
    if minimized:
        cmd.append("--minimized")
    if open_target:
        cmd += ["--open", open_target]
    if view:
        cmd += ["--view", view]
    subprocess.Popen(cmd, creationflags=_DETACHED if sys.platform == "win32" else 0, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def ensure_owner() -> str:
    """The queue's owner role, opening the window minimized when nobody owns it."""
    role = owner_role(strict=True)
    if role:
        return role
    launch_window(minimized=True)
    deadline = time.monotonic() + WINDOW_WAIT
    while time.monotonic() < deadline:
        role = owner_role()
        if role in ("window", "cli"):
            return role
        time.sleep(POLL)
    raise CliError(FAILED, "window_start_failed",
                   f"Opened Capstan to run the download, but it didn't answer within {WINDOW_WAIT:g} s. "
                   "Try capstan doctor, or add --here to download in this terminal.")


def _ask(cmd: str, args: dict | None = None) -> dict:
    try:
        r = service.request(cmd, args, timeout=30)
    except service.ServiceError as e:
        raise CliError(FAILED, e.code, e.message)
    if r is None:
        raise CliError(FAILED, "owner_gone", "Capstan closed while we were talking to it.")
    if r.get("error"):
        raise CliError(NOT_FOUND if r["error"]["code"] == "not_found" else FAILED, r["error"]["code"], r["error"]["message"])
    return r


def _dest(ns, repo_id):
    return os.path.abspath(ns.to) if ns.to else os.path.join(store.settings()["download_root"], check.folder_name(repo_id))


@command("download", "Download a quant (or a file): queued in the window, opened minimized if needed",
         arg("repo", help="owner/name or a huggingface.co link"),
         arg("what", help="A quant like Q4_K_M, or a file path in the repo"),
         arg("--to", help="Folder to save into (default: download folder\\<model name>)"),
         arg("--mmproj", help="Vision projector: a file name, or none (default: F16, else the smallest)"),
         arg("--wait", action="store_true", help="Stay and report progress until it finishes"),
         arg("--here", action="store_true", help="Download in this terminal instead of the window (Ctrl+C pauses)"),
         arg("--yes", action="store_true", help="Download even if it won't run on this PC or the disk looks short"),
         description="Check the fit and the disk, then queue the download in the Capstan window and print the\n"
                     "job id (the window opens minimized if it's closed). Split files come as one download; a\n"
                     "vision model brings its projector (mmproj). Follow it with --wait or capstan queue.")
def download(ns, out):
    r = call_hub(check.load_repo, ns.repo)
    raise_for(r)
    picked = check.pick_files(r, ns.what, mmproj=ns.mmproj or "auto")
    raise_for(picked)
    s = store.settings()
    level = None
    first = picked["files"][0]["path"]
    if first.lower().endswith(".gguf"):
        chat = check.is_chat(r.get("types"))
        shape = None
        if chat:
            try:
                shape = call_hub(check.shape_for, r["repo_id"], first, r.get("revision"))
            except CliError:
                shape = None
        f = check.fit_items([{"key": "pick", "size": picked["size"]}], shape, s["context"], s["judge"], s["kv_type"], chat)
        level = next(iter(f["est"].values()))["level"]
        if level == "none" and not ns.yes:
            raise CliError(WONT_FIT, "wont_fit", f"{picked['quant'] or first} ({gb(picked['size'])}) won't run on this PC "
                           f"at context {s['context']}. Pick a smaller quant (capstan check {r['repo_id']}) or add --yes.")
    dest = _dest(ns, r["repo_id"])
    free = machine.free_at(dest)
    drive = os.path.splitdrive(dest)[0].upper()
    names = {f["path"] for f in picked["files"]}

    def ours(j):            # a job for one of the files we're about to download (picked up, not added again)
        return j["repo_id"] == r["repo_id"] and j["filename"] in names and j["state"] != "done"

    jobs = queue_jobs()
    queued = {j["filename"]: j for j in jobs if ours(j)}
    need = 0
    for f in picked["files"]:
        j = queued.get(f["path"])
        if j:
            need += max(j["size"] - j["done"], 0)
        else:
            part = os.path.join(dest, *f["path"].split("/")) + ".part"
            have = os.path.getsize(part) if os.path.isfile(part) else 0
            need += max(f["size"] - have, 0)
    pending = sum(max(j["size"] - j["done"], 0) for j in jobs
                  if j["state"] != "done" and not ours(j) and os.path.splitdrive(j["local_dir"])[0].upper() == drive)
    if free is not None and free - pending < need and not ns.yes:
        raise CliError(WONT_FIT, "low_disk", f"Not enough space on {drive}: {gb(need)} needed, "
                       f"{gb(max(free - pending, 0))} free after the queue. Use --to another drive, or --yes.")
    payload = {"repo_id": r["repo_id"], "revision": r.get("revision"), "files": picked["files"],
               "local_dir": dest, "quant": picked["quant"]}

    role = owner_role(strict=True)
    if ns.here and role is None:
        code = session.run_here(out, add=payload)
        if code is not None:
            return code
        role = owner_role(strict=True)      # lost a race: someone else owns it now
    if ns.here and role == "window":
        out.note("The Capstan window is open, so the download goes there.")
    role = role or ensure_owner()
    added = _ask("add", payload)["added"]
    info = {"added": [{"id": j["id"], "filename": j["filename"], "size": j["size"], "local_dir": j["local_dir"]}
                      for j in added], "owner": role, "fit": level}
    new = {j["id"] for j in added}
    existing = []
    if len(added) < len(picked["files"]):
        # Some files were queued already (an earlier run, maybe paused or failed): pick those jobs up too.
        existing = [j for j in _ask("queue")["jobs"] if ours(j) and j["id"] not in new]
        stalled = [j["id"] for j in existing if j["state"] in ("paused", "error")]
        if stalled:
            _ask("resume", {"ids": stalled})
        info.update(existing=[j["id"] for j in existing], resumed=stalled)
    follow = [a["id"] for a in info["added"]] + info.get("existing", [])
    if ns.wait and follow:
        if out.json:
            out.event({"type": "added", **info})
        elif added:
            print(f"Queued in the Capstan {role}: " + ", ".join(a["id"] for a in info["added"])
                  + (f" (and continuing {', '.join(info['existing'])})" if existing else ""))
        else:
            print(f"Already in the queue: {', '.join(info['existing'])}" + (" (resumed)" if info["resumed"] else ""))
        return session.follow_ids(out, follow)
    if not added:
        out.data(info, lambda d: f"Already in the queue: {', '.join(d.get('existing') or [])}"
                 + (" (resumed)." if d.get("resumed") else ".") + "  Follow it: capstan queue")
        return
    out.data(info, lambda d: "\n".join([f"Queued in the Capstan {'window' if role == 'window' else 'terminal session'}:"]
                                       + [f"  {a['id']}  {a['filename']}  {gb(a['size'])}  -> {a['local_dir']}" for a in d["added"]]
                                       + ([f"  Continuing: {', '.join(d['existing'])}"] if d.get("existing") else [])
                                       + ["Follow it: capstan queue   (or capstan download ... --wait)"]))


@command("queue", "Every download: id, file, state, progress, speed, error")
def queue_cmd(ns, out):
    jobs = queue_jobs()

    def human(d):
        if not d["jobs"]:
            return "The queue is empty."
        rows = []
        for j in d["jobs"]:
            pct = f"{int(j['done'] * 100 / j['size'])}%" if j.get("size") else ""
            speed = f"{gb(j.get('speed') or 0)}/s" if j["state"] == "running" else ""
            rows.append([j["id"], j["filename"].rsplit("/", 1)[-1], j["state"], pct, gb(j.get("size")), speed, j.get("error") or ""])
        return render.table(rows, ["ID", "FILE", "STATE", "DONE", "SIZE", "SPEED", "NOTE"])
    out.data({"owner": owner_role(), "jobs": jobs}, human)


def _offline_queue() -> Queue:
    """The queue straight from queue.json, for edits while nobody owns it (nothing is running)."""
    return Queue(lambda ev: None)


def _ids(arg_ids: list[str]):
    return "all" if arg_ids == ["all"] else arg_ids


def _check_known(ids, jobs):
    if ids == "all":
        return
    known = {j["id"] for j in jobs}
    bad = [i for i in ids if i not in known]
    if bad:
        raise CliError(NOT_FOUND, "not_found", f"No job {', '.join(bad)} in the queue. See: capstan queue")


def _jobs_out(out, jobs, msg):
    out.data({"jobs": jobs}, lambda d: msg)


@command("pause", "Pause downloads (ids from capstan queue, or all)", arg("ids", nargs="+", help="Job ids, or all"))
def pause(ns, out):
    ids = _ids(ns.ids)
    role = owner_role(strict=True)
    if role in ("window", "cli"):
        return _jobs_out(out, _ask("pause", {"ids": ids})["jobs"], "Paused.")
    q = _offline_queue()
    _check_known(ids, q.snapshot())
    _jobs_out(out, q.snapshot(), "Nothing is running; it stays paused.")


@command("resume", "Resume paused or failed downloads (the window opens minimized if needed)",
         arg("ids", nargs="+", help="Job ids, or all"),
         arg("--wait", action="store_true", help="Stay and report progress until they finish"),
         arg("--here", action="store_true", help="Download in this terminal instead of the window"))
def resume(ns, out):
    ids = _ids(ns.ids)
    _check_known(ids, queue_jobs())
    role = owner_role(strict=True)
    if ns.here and role is None:
        code = session.run_here(out, resume=ids)
        if code is not None:
            return code
    role = role or ensure_owner()
    jobs = _ask("resume", {"ids": ids})["jobs"]
    if ns.wait:
        targets = [j["id"] for j in jobs if (ids == "all" or j["id"] in ids) and j["state"] != "done"]
        return session.follow_ids(out, targets)
    _jobs_out(out, jobs, f"Resumed in the Capstan {role}.")


@command("cancel", "Cancel a download and delete its partial file. Needs --yes",
         arg("id", help="Job id from capstan queue"),
         arg("--yes", action="store_true", help="Really cancel and delete the partial file"))
def cancel(ns, out):
    if not ns.yes:
        raise CliError(USAGE, "needs_yes", f"Add --yes to cancel {ns.id} and delete its partial file.")
    role = owner_role(strict=True)
    if role in ("window", "cli"):
        return _jobs_out(out, _ask("cancel", {"id": ns.id})["jobs"], f"Cancelled {ns.id}.")
    q = _offline_queue()
    _check_known([ns.id], q.snapshot())
    q.cancel(ns.id)
    _jobs_out(out, q.snapshot(), f"Cancelled {ns.id}.")


@command("clear", "Remove finished downloads from the queue list (files stay)")
def clear(ns, out):
    role = owner_role(strict=True)
    if role in ("window", "cli"):
        return _jobs_out(out, _ask("clear")["jobs"], "Cleared finished downloads.")
    q = _offline_queue()
    q.clear_finished()
    _jobs_out(out, q.snapshot(), "Cleared finished downloads.")


@command("open", "Open the Capstan window, optionally at a repo or a view",
         arg("repo", nargs="?", help="owner/name or a huggingface.co link to open"),
         arg("--view", choices=["library", "queue", "settings"], help="Open on this view"))
def open_cmd(ns, out):
    role = owner_role(strict=True)
    if role == "window":
        _ask("show", {"open": ns.repo, "view": ns.view})
        return out.data({"opened": True, "already_open": True}, lambda d: "Capstan is open.")
    launch_window(minimized=False, open_target=ns.repo, view=ns.view)
    out.data({"opened": True, "already_open": False}, lambda d: "Opening Capstan.")
