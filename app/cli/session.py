"""Following downloads from the terminal, and the `--here` session that owns the queue itself."""
from __future__ import annotations

import os
import queue as _q
import sys
import threading
import time

from cli import render
from cli.main import FAILED, OK, PAUSED, CliError
from core import service, store
from core.downloads import Queue

HANDOVER_WAIT = 20.0      # seconds a handed-over session waits for the window to take the pipe
TERMINAL = ("done", "error", "paused", "cancelled")


class Progress:
    """Draws the jobs this terminal cares about: NDJSON for agents, one live line for people."""

    def __init__(self, out, ids):
        self.out, self.ids = out, ids       # ids: a set the caller may grow
        self.jobs: dict[str, dict] = {}
        self.last: dict[str, tuple] = {}
        self.tty = render.is_tty()
        self.drawn = False

    def update(self, jobs: list[dict]) -> bool:
        """Feed a full queue snapshot. True once every job of ours is done, failed, paused or gone.
        A job missing from the snapshot was cancelled (in the window, or by another terminal),
        unless we already saw it finish: then it was only cleared from the list."""
        ids = list(self.ids.copy())       # pipe threads may add ids meanwhile (copy() is atomic)
        present = set()
        for j in jobs:
            present.add(j["id"])
            if j["id"] in ids:
                self.jobs[j["id"]] = j
                self._draw(j)
        for i in ids:
            if i not in present and (self.jobs.get(i) or {}).get("state") not in ("cancelled", "done"):
                gone = {"id": i, "filename": i, "done": 0, "size": 0, **(self.jobs.get(i) or {}), "state": "cancelled"}
                self.jobs[i] = gone
                self._draw(gone)
        mine = [self.jobs.get(i) for i in ids]
        return bool(mine) and all(j and j["state"] in TERMINAL for j in mine)

    def _draw(self, j):
        total = j.get("size") or 0
        pct = int(j["done"] * 100 / total) if total else 0
        now = time.monotonic()
        prev = self.last.get(j["id"])
        if self.out.json:
            if prev and prev[0] == j["state"] and (pct == prev[1] or now - prev[2] < 1.0):
                return
            self.last[j["id"]] = (j["state"], pct, now)
            self.out.event({"type": "progress", "id": j["id"], "filename": j["filename"], "state": j["state"],
                            "done": j["done"], "total": total, "speed": j.get("speed", 0), "error": j.get("error")})
            return
        name = j["filename"].rsplit("/", 1)[-1]
        if self.tty:
            speed = f"  {render.gb(j.get('speed') or 0)}/s" if j["state"] == "running" else ""
            line = f"{name}  {render.gb(j['done'])}/{render.gb(total)}  {pct}%  {j['state']}{speed}"
            sys.stdout.write("\r" + line[:118].ljust(118))
            sys.stdout.flush()
            self.drawn = True
        elif not prev or prev[0] != j["state"] or pct // 10 != prev[1] // 10:
            self.last[j["id"]] = (j["state"], pct, now)
            print(f"{name}  {pct}%  {j['state']}")

    def finish(self) -> int:
        if self.drawn:
            sys.stdout.write("\n")
        ids = list(self.ids.copy())
        states = {i: (self.jobs.get(i) or {}).get("state", "unknown") for i in ids}
        if self.out.json:
            self.out.event({"type": "result", "jobs": states})
        else:
            for i in ids:
                j = self.jobs.get(i) or {"filename": i, "state": "unknown"}
                if j["state"] == "done":
                    print(f"Downloaded {j.get('path') or j['filename']}")
                elif j["state"] == "error":
                    print(f"Failed: {j['filename']}: {j.get('error')}")
                elif j["state"] == "cancelled":
                    print(f"Cancelled: {j['filename']} is no longer in the queue.")
                else:
                    print(f"Paused, not finished: {j['filename']}. Resume with: capstan resume {i}")
        if any(s in ("error", "cancelled", "unknown") for s in states.values()):
            return FAILED
        if all(s == "done" for s in states.values()):
            return OK
        return PAUSED


def _ping_role():
    try:
        r = service.request("ping", timeout=3)
    except service.ServiceError:
        return "unreachable"
    return r.get("role") if r else None


def follow_ids(out, ids: list[str], settle: float = 0.0) -> int:
    """Follow these jobs in whoever owns the queue until each is done, failed or paused.

    settle: right after a hand-over the jobs are still paused until the new owner resumes them,
    so for this many seconds "paused" only counts once a job has been seen moving again.
    """
    prog = Progress(out, set(ids))
    if not ids:
        return prog.finish()
    until = time.monotonic() + settle
    moving: set[str] = set()

    def finished(jobs) -> bool:
        end = prog.update(jobs)
        moving.update(j["id"] for j in jobs if j["id"] in prog.ids and j["state"] in ("queued", "running", "verifying"))
        if end and time.monotonic() < until:
            waiting = [i for i in prog.ids if (prog.jobs.get(i) or {}).get("state") == "paused" and i not in moving]
            return not waiting
        return end

    for _ in range(6):          # the owner may change hands (terminal -> window); follow the new one
        try:
            for ev in service.follow():
                if ev.get("type") == "following":
                    r = service.request("queue") or {}
                    if finished(r.get("jobs", [])):
                        return prog.finish()
                elif ev.get("type") == "handover" and set(ev.get("ids") or []) & prog.ids:
                    until = time.monotonic() + HANDOVER_WAIT     # paused for a moment, not for good
                    moving.difference_update(ev["ids"])
                elif ev.get("type") == "queue" and finished(ev["jobs"]):
                    return prog.finish()
        except service.ServiceError as e:
            raise CliError(FAILED, e.code, e.message)
        if _ping_role() not in ("window", "cli"):
            break
    prog.update(store.load_queue())        # owner gone: the file has the last word (paused on close)
    return prog.finish()


def run_here(out, add: dict | None = None, resume=None) -> int | None:
    """Own the queue in this terminal and run our jobs. None if someone else owns it already."""
    events: _q.Queue = _q.Queue()
    holder: dict = {}
    mine: set[str] = set()
    handed: list[str] = []
    handed_evt = threading.Event()

    def on_event(ev):
        o = holder.get("owner")
        if o and ev.get("type") in ("queue", "downloaded"):
            o.broadcast(ev)
        if ev.get("type") == "queue":
            events.put(ev["jobs"])

    q = Queue(on_event)

    def missing(ids):
        if ids == "all":
            return None
        bad = [i for i in ids if not q.has(i)]
        return {"error": {"code": "not_found", "message": f"No job {', '.join(bad)} in the queue."}} if bad else None

    def h_add(a):
        os.makedirs(a["local_dir"], exist_ok=True)
        added = q.add(a["repo_id"], a.get("revision"), a["files"], a["local_dir"], a.get("quant"))
        mine.update(j["id"] for j in added)
        return {"added": added}

    def h_pause(a):
        ids = a.get("ids") or []
        return missing(ids) or (q.pause_ids(ids) or {"jobs": q.snapshot()})

    def h_resume(a):
        ids = a.get("ids") or []
        if missing(ids):
            return missing(ids)
        q.resume_ids(ids)
        mine.update(j["id"] for j in q.snapshot() if (ids == "all" or j["id"] in ids) and j["state"] not in ("done",))
        return {"jobs": q.snapshot()}

    def h_cancel(a):
        if not q.has(a.get("id", "")):
            return {"error": {"code": "not_found", "message": f"No job {a.get('id')} in the queue."}}
        q.cancel(a["id"])
        mine.discard(a["id"])
        return {"jobs": q.snapshot()}

    def h_clear(a):
        q.clear_finished()
        return {"jobs": q.snapshot()}

    def h_handover(a):
        ids = [j["id"] for j in q.snapshot() if j["id"] in mine and j["state"] != "done"]
        handed[:] = ids
        handed_evt.set()                   # before pausing: our own "paused" isn't the end of the story
        holder["owner"].broadcast({"type": "handover", "ids": ids})   # nor for other terminals following them
        q.pause_ids(ids)                   # persisted before we answer: the window loads this file next
        return {"ids": ids}

    ready = threading.Event()   # set once our own jobs are in: a hand-over before that would miss them

    def after_ready(fn):
        def wrapped(a):
            ready.wait(10)
            return fn(a)
        return wrapped

    owner = service.Owner("cli", {"queue": after_ready(lambda a: {"jobs": q.snapshot()}),
                                  **{k: after_ready(f) for k, f in (("add", h_add), ("pause", h_pause),
                                     ("resume", h_resume), ("cancel", h_cancel), ("clear", h_clear),
                                     ("handover", h_handover))}})
    if not owner.start():
        return None
    holder["owner"] = owner
    prog = Progress(out, mine)
    code = None
    try:
        if add:
            added = h_add(add)["added"]
            new = {j["id"] for j in added}
            # Parts already queued (paused or failed from an earlier run): take them up too.
            names = {f["path"] for f in add["files"]}
            existing = [j["id"] for j in q.snapshot() if j["repo_id"] == add["repo_id"]
                        and j["filename"] in names and j["state"] != "done" and j["id"] not in new]
            if existing:
                q.resume_ids(existing)
                mine.update(existing)
            if out.json:
                out.event({"type": "added", "added": added, "existing": existing, "owner": "cli"})
            elif existing and not added:
                print(f"Already in the queue ({', '.join(existing)}): continuing it here. Ctrl+C pauses.")
            else:
                print(f"Downloading here ({len(added)} file{'s' if len(added) != 1 else ''}). Ctrl+C pauses.")
        if resume:
            r = h_resume({"ids": resume})
            if r.get("error"):
                raise CliError(3, "not_found", r["error"]["message"])
        ready.set()
        if not mine:                       # nothing of ours to run: say so and let go of the pipe
            if out.json:
                out.event({"type": "result", "jobs": {}})
            else:
                print("Nothing to resume: those downloads are finished.")
            code = OK
        while not events.empty():          # snapshots from before our own setup (e.g. still paused)
            events.get_nowait()
        while code is None and not handed_evt.is_set():
            try:
                jobs = events.get(timeout=0.5)
            except _q.Empty:
                jobs = q.snapshot()
            if handed_evt.is_set() or prog.update(jobs):
                break
        if code is None and not handed_evt.is_set():
            code = prog.finish()
    except KeyboardInterrupt:
        ready.set()
        q.pause_ids(list(mine))
        prog.update(q.snapshot())
        code = prog.finish()
    finally:
        ready.set()
        owner.stop()
        if not handed_evt.is_set():
            q.shutdown()
    if code is not None:
        return code
    # The window opened and took the downloads over: keep reporting until they really finish.
    out.note("Capstan window took over the downloads.")
    deadline = time.monotonic() + HANDOVER_WAIT
    while time.monotonic() < deadline and _ping_role() != "window":
        time.sleep(0.2)
    return follow_ids(out, handed, settle=HANDOVER_WAIT)
