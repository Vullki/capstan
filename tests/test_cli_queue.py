"""1.6.0: `capstan download`, queue control, --wait, --here and the hand-over to the window."""
import json
import os
import sys
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))

from clihelp import CliTestBase  # noqa: E402
from cli import queue as cliq, session  # noqa: E402
from core import check, downloads, machine, service, store  # noqa: E402

GB = 1024 ** 3


def repo():
    files = [{"path": "m-Q4_K_M.gguf", "size": 2 * GB, "sha256": "a" * 64}]
    return {"repo_id": "o/m-GGUF", "revision": None, "types": ["text"], "vision_projector": False,
            "gguf": [{"key": "m-Q4_K_M.gguf", "files": files, "size": 2 * GB, "parts": 1, "name": "m-Q4_K_M.gguf",
                      "label": "Q4_K_M", "quant": "Q4_K_M", "folder": "", "mmproj": False,
                      "header_file": "m-Q4_K_M.gguf"}], "other": []}


def est(level):
    return {"vram": 10 * GB, "ram": 8 * GB, "gpu": True, "est": {"m-Q4_K_M.gguf": {"level": level, "need": 3 * GB}}}


def job(i, state, done=0, size=100):
    return {"id": i, "repo_id": "o/m-GGUF", "revision": None, "filename": f"{i}.gguf", "size": size, "sha256": None,
            "local_dir": "D:\\Models\\m", "quant": "Q4_K_M", "state": state, "done": done, "speed": 0, "error": None,
            "added": 0, "path": None}


class FakeService:
    """service.request / service.follow stand-ins with a scripted owner."""

    def __init__(self, roles, added=None, events=None, queue=None):
        self.roles = list(roles)          # successive ping answers (last one repeats)
        self.sent = []
        self.added = [job("j1", "queued", size=2 * GB)] if added is None else added
        self.events = events or []
        self.role = self.roles[0]
        self.queue = queue or []

    def request(self, cmd, args=None, timeout=5.0):
        self.sent.append((cmd, args))
        if cmd == "ping":
            role = self.roles.pop(0) if len(self.roles) > 1 else self.roles[0]
            self.role = role
            return {"role": role, "version": "x", "protocol": 1} if role else None
        if not getattr(self, "role", None):
            return None                    # no owner: the real service answers None to everything
        if cmd == "add":
            return {"added": self.added}
        if cmd == "queue":
            return {"jobs": self.queue}
        if cmd == "resume":              # like the real owner: paused/failed jobs go back in line
            for j in self.queue:
                if (args["ids"] == "all" or j["id"] in args["ids"]) and j["state"] in ("paused", "error"):
                    j["state"] = "queued"
        return {"jobs": self.queue}

    def follow(self, timeout=5.0):
        yield {"type": "following", "role": "window"}
        yield from self.events


class DownloadTestBase(CliTestBase):
    def setUp(self):
        super().setUp()
        self.launched = []
        ps = [mock.patch.object(check, "load_repo", return_value=repo()),
              mock.patch.object(check, "shape_for", return_value=None),
              mock.patch.object(check, "fit_items", return_value=est("fits")),
              mock.patch.object(machine, "free_at", return_value=500 * GB),
              mock.patch.object(cliq, "launch_window", lambda **kw: self.launched.append(kw)),
              mock.patch.object(cliq, "WINDOW_WAIT", 0.3), mock.patch.object(cliq, "POLL", 0.05)]
        for p in ps:
            p.start()
            self.addCleanup(p.stop)

    def fake(self, fs):
        for name in ("request", "follow"):
            p = mock.patch.object(service, name, getattr(fs, name))
            p.start()
            self.addCleanup(p.stop)
        return fs


class DownloadTest(DownloadTestBase):
    def test_download_with_window_owner_adds_and_returns_ids(self):
        fs = self.fake(FakeService(["window"]))
        code, data = self.run_json("download", "o/m-GGUF", "Q4_K_M")
        self.assertEqual(code, 0)
        self.assertEqual(data["added"][0]["id"], "j1")
        self.assertEqual(data["owner"], "window")
        add = next(a for c, a in fs.sent if c == "add")
        self.assertEqual(add["local_dir"], os.path.join(store.settings()["download_root"], "m"))
        self.assertEqual([f["path"] for f in add["files"]], ["m-Q4_K_M.gguf"])
        self.assertEqual(self.launched, [])

    def test_download_without_owner_launches_minimized(self):
        self.fake(FakeService([None, None, "window"]))
        code, data = self.run_json("download", "o/m-GGUF", "Q4_K_M")
        self.assertEqual(code, 0)
        self.assertEqual(self.launched, [{"minimized": True}])

    def test_window_start_timeout_is_1(self):
        self.fake(FakeService([None]))
        code, data = self.run_json("download", "o/m-GGUF", "Q4_K_M")
        self.assertEqual(code, 1)
        self.assertEqual(data["error"]["code"], "window_start_failed")

    def test_wont_fit_is_4_without_yes(self):
        fs = self.fake(FakeService(["window"]))
        with mock.patch.object(check, "fit_items", return_value=est("none")):
            self.assertEqual(self.run_json("download", "o/m-GGUF", "Q4_K_M")[0], 4)
            self.assertFalse(any(c == "add" for c, _ in fs.sent))
            self.assertEqual(self.run_json("download", "o/m-GGUF", "Q4_K_M", "--yes")[0], 0)

    def test_low_disk_is_4(self):
        self.fake(FakeService(["window"], queue=[job("old", "paused", done=0, size=9 * GB)]))
        with mock.patch.object(machine, "free_at", return_value=10 * GB):
            code, data = self.run_json("download", "o/m-GGUF", "Q4_K_M", "--to", "D:\\Models\\m")
        self.assertEqual(code, 4)
        self.assertEqual(data["error"]["code"], "low_disk")

    def test_unknown_quant_is_3_with_choices(self):
        self.fake(FakeService(["window"]))
        code, data = self.run_json("download", "o/m-GGUF", "Q9")
        self.assertEqual(code, 3)
        self.assertEqual(data["error"]["choices"], ["Q4_K_M"])

    def test_wait_paused_is_6(self):
        self.fake(FakeService(["window"], queue=[job("j1", "running")],
                              events=[{"type": "queue", "jobs": [job("j1", "paused", done=40)]}]))
        code, out, _ = self.run_cli("download", "o/m-GGUF", "Q4_K_M", "--wait")
        self.assertEqual(code, 6)
        self.assertIn("capstan resume j1", out)

    def test_progress_ndjson_when_piped(self):
        evs = [{"type": "queue", "jobs": [job("j1", "running", done=50 * 2 ** 20, size=2 * GB)]},
               {"type": "queue", "jobs": [job("j1", "done", done=2 * GB, size=2 * GB)]}]
        self.fake(FakeService(["window"], queue=[job("j1", "queued", size=2 * GB)], events=evs))
        code, out, _ = self.run_cli("download", "o/m-GGUF", "Q4_K_M", "--wait", "--json")
        self.assertEqual(code, 0)
        lines = [json.loads(line) for line in out.splitlines() if line.strip()]
        self.assertEqual(lines[0]["type"], "added")
        self.assertIn("progress", [line["type"] for line in lines])
        self.assertEqual(lines[-1], {"type": "result", "jobs": {"j1": "done"}})
        self.assertNotIn("\r", out)

    def test_bare_lists_queue_commands(self):
        self.fake(FakeService([None]))
        code, out, _ = self.run_cli()
        for name in ("download", "queue", "pause", "resume", "cancel", "open"):
            self.assertIn(name, out)


class QueueControlTest(DownloadTestBase):
    def test_queue_without_owner_reads_file(self):
        self.fake(FakeService([None]))
        store.save_queue([job("a", "paused", done=50)])
        code, data = self.run_json("queue")
        self.assertEqual((code, [j["id"] for j in data["jobs"]]), (0, ["a"]))

    def test_cancel_needs_yes(self):
        fs = self.fake(FakeService(["window"], queue=[job("a", "running")]))
        self.assertEqual(self.run_json("cancel", "a")[0], 2)
        self.assertFalse(any(c == "cancel" for c, _ in fs.sent))

    def test_cancel_without_owner_edits_queue_file(self):
        self.fake(FakeService([None]))
        d = os.path.join(self.tmp, "m")
        os.makedirs(d)
        j = job("a", "paused")
        j["local_dir"] = d
        part = os.path.join(d, "a.gguf.part")
        open(part, "wb").close()
        store.save_queue([j, job("b", "done")])
        self.assertEqual(self.run_json("cancel", "a", "--yes")[0], 0)
        self.assertEqual([x["id"] for x in store.load_queue()], ["b"])
        self.assertFalse(os.path.exists(part))
        self.assertEqual(self.launched, [])

    def test_unknown_job_is_3(self):
        self.fake(FakeService([None]))
        self.assertEqual(self.run_json("pause", "zzz")[0], 3)

    def test_pause_goes_to_owner(self):
        fs = self.fake(FakeService(["window"], queue=[job("a", "running")]))
        self.assertEqual(self.run_json("pause", "all")[0], 0)
        self.assertIn(("pause", {"ids": "all"}), fs.sent)

    def test_open_with_window_sends_show(self):
        fs = self.fake(FakeService(["window"]))
        self.assertEqual(self.run_json("open", "o/m-GGUF", "--view", "library")[0], 0)
        self.assertIn(("show", {"open": "o/m-GGUF", "view": "library"}), fs.sent)

    def test_open_without_window_launches_it(self):
        self.fake(FakeService([None]))
        self.assertEqual(self.run_json("open", "o/m-GGUF")[0], 0)
        self.assertEqual(self.launched, [{"minimized": False, "open_target": "o/m-GGUF", "view": None}])


class HereSessionTest(CliTestBase):
    """A real Owner on a test pipe; downloads never start a process."""

    def setUp(self):
        super().setUp()
        for p in (mock.patch.object(downloads.Queue, "_start", lambda q, j: j.update(state="running")),
                  mock.patch.object(session, "HANDOVER_WAIT", 0.5)):
            p.start()
            self.addCleanup(p.stop)

    def test_here_session_handover_returns_ids(self):
        d = os.path.join(self.tmp, "m")
        files = [{"path": "x.gguf", "size": 100, "sha256": None}]
        result = {}

        def run():
            result["code"] = session.run_here(_Out(), add={"repo_id": "o/m", "revision": None, "files": files,
                                                           "local_dir": d, "quant": "Q4_K_M"})
        t = threading.Thread(target=run, daemon=True)
        t.start()
        deadline = time.monotonic() + 5
        r = None
        while time.monotonic() < deadline:
            r = service.request("ping")
            if r:
                break
            time.sleep(0.05)
        self.assertEqual(r["role"], "cli")
        h = service.request("handover")
        self.assertEqual(len(h["ids"]), 1)
        t.join(10)
        self.assertFalse(t.is_alive())
        self.assertEqual(result["code"], 6)          # nobody took over in this test: paused, not finished
        self.assertEqual(store.load_queue()[0]["state"], "paused")


    def test_handover_follows_through_the_window(self):
        d = os.path.join(self.tmp, "m")
        files = [{"path": "x.gguf", "size": 100, "sha256": None}]
        followed, result = [], {}

        def fake_follow(out, ids, settle=0.0):
            followed.append((ids, settle))
            return 0
        with mock.patch.object(session, "follow_ids", fake_follow):
            t = threading.Thread(target=lambda: result.setdefault("code", session.run_here(
                _Out(), add={"repo_id": "o/m", "revision": None, "files": files, "local_dir": d, "quant": "Q"})),
                daemon=True)
            t.start()
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline and not service.request("ping"):
                time.sleep(0.05)
            ids = service.request("handover")["ids"]
            t.join(10)
        self.assertEqual(result["code"], 0)                 # reported the window's real result
        self.assertEqual(followed[0][0], ids)
        self.assertGreater(followed[0][1], 0)               # gives the window time to resume them


class FollowSettleTest(CliTestBase):
    def test_paused_right_after_handover_is_not_final(self):
        class FS:
            def request(self, cmd, args=None, timeout=5.0):
                return {"jobs": [job("a", "paused")]} if cmd == "queue" else {"role": "window"}

            def follow(self, timeout=5.0):
                yield {"type": "following"}
                yield {"type": "queue", "jobs": [job("a", "running", done=50)]}
                yield {"type": "queue", "jobs": [job("a", "done", done=100)]}
        fs = FS()
        with mock.patch.object(service, "request", fs.request), mock.patch.object(service, "follow", fs.follow):
            self.assertEqual(session.follow_ids(_Out(), ["a"], settle=10), 0)
            self.assertEqual(session.follow_ids(_Out(), ["a"]), 6)    # without settle, paused is final


class _Out:
    json = True

    def event(self, obj):
        pass

    def note(self, text):
        pass

    def data(self, obj, human=None):
        pass


if __name__ == "__main__":
    unittest.main()
