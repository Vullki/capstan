"""1.6.0: the window owns the queue pipe; a second start hands over to it."""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

from core import downloads, service, store  # noqa: E402

import api as api_mod  # noqa: E402
import main as main_mod  # noqa: E402


class FakeWindow:
    def __init__(self):
        self.js, self.calls = [], []

    def evaluate_js(self, js):
        self.js.append(js)

    def restore(self):
        self.calls.append("restore")

    def show(self):
        self.calls.append("show")


class FakeOwner:
    def __init__(self):
        self.events = []

    def broadcast(self, ev):
        self.events.append(ev)


def job(i, state):
    return {"id": i, "repo_id": "o/r", "revision": None, "filename": f"{i}.gguf", "size": 10, "sha256": None,
            "local_dir": "C:\\m", "quant": "Q4_K_M", "state": state, "done": 0, "speed": 0, "error": None,
            "added": 0, "path": None}


class WindowOwnerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.p = [mock.patch.object(store, "DATA_DIR", self.tmp),
                  mock.patch.object(downloads.Queue, "_start", lambda q, j: j.update(state="running")),
                  mock.patch.object(api_mod, "_bring_to_front", lambda w: None)]
        for p in self.p:
            p.start()
        self.api = api_mod.Api()
        self.win = FakeWindow()
        self.api.attach(self.win)
        self.owner = FakeOwner()
        self.api._owner = self.owner
        self.h = self.api._owner_handlers()

    def tearDown(self):
        for p in self.p:
            p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_add_handler_queues_files(self):
        local = os.path.join(self.tmp, "models")
        r = self.h["add"]({"repo_id": "o/r", "revision": None, "local_dir": local, "quant": "Q4_K_M",
                           "files": [{"path": "a.gguf", "size": 5, "sha256": None}]})
        self.assertEqual([j["filename"] for j in r["added"]], ["a.gguf"])
        self.assertTrue(os.path.isdir(local))
        self.assertEqual(self.h["queue"]({})["jobs"][0]["filename"], "a.gguf")

    def test_pause_all_and_resume_ids(self):
        q = self.api._queue
        q.jobs = [job("a", "running"), job("b", "queued"), job("c", "done")]
        self.h["pause"]({"ids": "all"})
        self.assertEqual([j["state"] for j in q.jobs], ["paused", "paused", "done"])
        self.h["resume"]({"ids": ["b"]})
        self.assertEqual([j["state"] for j in q.jobs], ["paused", "running", "done"])

    def test_unknown_job_is_not_found(self):
        self.assertEqual(self.h["pause"]({"ids": ["zzz"]})["error"]["code"], "not_found")
        self.assertEqual(self.h["cancel"]({"id": "zzz"})["error"]["code"], "not_found")

    def test_show_emits_open_event(self):
        self.h["show"]({"open": "o/r", "view": None})
        self.assertIn("restore", self.win.calls)
        self.assertTrue(any('"type": "open"' in js and '"target": "o/r"' in js for js in self.win.js))

    def test_events_are_broadcast(self):
        self.api._emit({"type": "queue", "jobs": []})
        self.api._emit({"type": "fonts", "weights": []})
        self.assertEqual(self.owner.events, [{"type": "queue", "jobs": []}])


class OwnQueueTest(unittest.TestCase):
    def test_handed_jobs_resume_as_soon_as_the_window_owns_the_pipe(self):
        class Q:
            resumed = None

            def resume_ids(self, ids):
                Q.resumed = ids

        class A:
            _queue, _owner = Q(), None

        class O:
            def start(self):
                return True
        a = A()
        self.assertTrue(main_mod.own_queue(a, O(), {"action": "own", "handed": ["x"]}))
        self.assertEqual(Q.resumed, ["x"])
        self.assertIsNotNone(a._owner)


class StartOrForwardTest(unittest.TestCase):
    def test_second_start_forwards_show(self):
        sent = []

        def req(cmd, args=None, timeout=5.0):
            sent.append((cmd, args))
            return {"role": "window"} if cmd == "ping" else {"ok": True}
        with mock.patch.object(service, "request", req):
            r = main_mod.claim(open_target="o/r", view="library")
        self.assertEqual(r["action"], "forwarded")
        self.assertIn(("show", {"open": "o/r", "view": "library"}), sent)

    def test_cli_owner_hands_over(self):
        def req(cmd, args=None, timeout=5.0):
            return {"role": "cli"} if cmd == "ping" else {"ids": ["a", "b"]}
        with mock.patch.object(service, "request", req):
            self.assertEqual(main_mod.claim(None, None), {"action": "own", "handed": ["a", "b"]})

    def test_no_owner_means_own(self):
        with mock.patch.object(service, "request", lambda *a, **k: None):
            self.assertEqual(main_mod.claim(None, None), {"action": "own", "handed": []})

    def test_unreachable_owner_still_opens(self):
        def req(*a, **k):
            raise service.ServiceError("no_reply", "x")
        with mock.patch.object(service, "request", req):
            self.assertEqual(main_mod.claim(None, None), {"action": "own", "handed": []})


if __name__ == "__main__":
    unittest.main()
