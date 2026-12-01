"""1.6.0 final review: every finding that entered the fix pass has a test here that failed first."""
import io
import json
import os
import sys
import threading
import time
import unittest
from multiprocessing.connection import Client
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))

from clihelp import CliTestBase  # noqa: E402
from test_cli_queue import DownloadTestBase, FakeService, _Out, job  # noqa: E402
from cli import inspect as cli_inspect, queue as cliq, render, session  # noqa: E402
from core import account, downloads, service, store  # noqa: E402


def _ping_until_owner(seconds=5):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        r = service.request("ping")
        if r:
            return r
        time.sleep(0.05)
    return None


class HereEmptySessionTest(CliTestBase):
    """Critical 1: a --here session with nothing of its own to run must end, not hang."""

    def setUp(self):
        super().setUp()
        for p in (mock.patch.object(downloads.Queue, "_start", lambda q, j: j.update(state="running")),
                  mock.patch.object(session, "HANDOVER_WAIT", 0.5)):
            p.start()
            self.addCleanup(p.stop)

    def run_bounded(self, fn, seconds=8):
        box = {}
        t = threading.Thread(target=lambda: box.setdefault("code", fn()), daemon=True)
        t.start()
        t.join(seconds)
        self.assertFalse(t.is_alive(), "session hung")
        return box["code"]

    def test_resume_all_here_on_empty_queue_ends(self):
        code = self.run_bounded(lambda: session.run_here(_Out(), resume="all"))
        self.assertEqual(code, 0)
        self.assertIsNone(service.request("ping"))          # and the pipe is free again

    def test_resume_done_job_here_ends(self):
        store.save_queue([job("d", "done")])
        self.assertEqual(self.run_bounded(lambda: session.run_here(_Out(), resume=["d"])), 0)

    def test_paused_duplicate_is_resumed_as_ours(self):
        d = os.path.join(self.tmp, "m")
        j = job("p", "paused")
        j.update(local_dir=d, filename="x.gguf", repo_id="o/m")
        store.save_queue([j])
        payload = {"repo_id": "o/m", "revision": None, "files": [{"path": "x.gguf", "size": 100, "sha256": None}],
                   "local_dir": d, "quant": "Q"}
        started = {}

        def run():
            return session.run_here(_Out(), add=payload)
        t = threading.Thread(target=lambda: started.setdefault("code", run()), daemon=True)
        t.start()
        r = _ping_until_owner()
        self.assertEqual(r["role"], "cli")
        jobs = service.request("queue")["jobs"]
        self.assertEqual(jobs[0]["state"], "running")        # the paused duplicate was resumed
        service.request("pause", {"ids": ["p"]})
        t.join(8)
        self.assertEqual(started["code"], 6)

    def test_follow_nothing_returns_at_once(self):
        self.assertEqual(self.run_bounded(lambda: session.follow_ids(_Out(), [])), 0)


class VanishedJobTest(unittest.TestCase):
    """Important 2: a followed job that is cancelled must end the wait (exit 1), not hang."""

    def test_cancelled_job_ends_wait(self):
        class FS:
            def request(self, cmd, args=None, timeout=5.0):
                return {"jobs": [job("a", "running")]} if cmd == "queue" else {"role": "window"}

            def follow(self, timeout=5.0):
                yield {"type": "following"}
                yield {"type": "queue", "jobs": []}              # cancelled in the window
                time.sleep(30)
        fs = FS()
        box = {}
        with mock.patch.object(service, "request", fs.request), mock.patch.object(service, "follow", fs.follow):
            t = threading.Thread(target=lambda: box.setdefault("code", session.follow_ids(_Out(), ["a"])), daemon=True)
            t.start()
            t.join(5)
        self.assertFalse(t.is_alive(), "follow hung on a cancelled job")
        self.assertEqual(box["code"], 1)


class SlowFollowerTest(CliTestBase):
    """Important 3: a follower that stops reading must never block the owner's broadcasts."""

    def test_stuck_follower_does_not_block_broadcast(self):
        o = service.Owner("window", {})
        self.assertTrue(o.start())
        self.addCleanup(o.stop)
        c = Client(service.pipe_name(), family="AF_PIPE", authkey=service.load_key())
        c.send({"protocol": service.PROTOCOL, "cmd": "follow", "args": {}})
        self.assertEqual(c.recv()["type"], "following")     # registered; from here on it never reads
        big = {"type": "queue", "jobs": [job(str(i), "running") for i in range(40)]}
        done = threading.Event()

        def blast():
            for _ in range(600):
                o.broadcast(big)
            done.set()
        threading.Thread(target=blast, daemon=True).start()
        self.assertTrue(done.wait(5), "broadcast blocked on a follower that doesn't read")
        c.close()

    def test_downloaded_event_is_sent_outside_the_queue_lock(self):
        held = {}
        q = downloads.Queue(lambda ev: None)

        def on_event(ev):
            if ev["type"] == "downloaded":
                got = []

                def probe():
                    ok = q.lock.acquire(timeout=0.5)
                    got.append(ok)
                    if ok:
                        q.lock.release()
                t = threading.Thread(target=probe)
                t.start()
                t.join()
                held["free"] = got[0]
        q.on_event = on_event
        q.jobs = [job("a", "running")]

        class P:
            returncode = 0
            stdout = iter([json.dumps({"type": "done", "path": "C:\\m\\a.gguf"}) + "\n"])

            def wait(self):
                return 0
        p = P()
        q.procs["a"] = p
        with mock.patch.object(store, "add_history"):
            q._watch("a", p)
        self.assertTrue(held.get("free"), "downloaded was emitted while holding Queue.lock")


class UnreachableOwnerTest(DownloadTestBase):
    """Important 4: a hung or re-keyed owner means a clear error, never a second writer."""

    def setUp(self):
        super().setUp()

        def req(cmd, args=None, timeout=5.0):
            raise service.ServiceError("key_mismatch", "The running Capstan didn't accept this key.")
        p = mock.patch.object(service, "request", req)
        p.start()
        self.addCleanup(p.stop)
        store.save_queue([job("a", "paused"), job("b", "done")])

    def test_pause_cancel_clear_open_refuse(self):
        for argv in (["pause", "a"], ["cancel", "a", "--yes"], ["clear"], ["open"]):
            code, data = self.run_json(*argv)
            self.assertEqual(code, 1, argv)
            self.assertEqual(data["error"]["code"], "key_mismatch", argv)
            self.assertIn("key", data["error"]["message"])
        self.assertEqual([j["id"] for j in store.load_queue()], ["a", "b"])   # file untouched
        self.assertEqual(self.launched, [])


class DuplicateDownloadTest(DownloadTestBase):
    """Important 5: downloading something already queued resumes it and can be followed."""

    def test_paused_duplicate_is_resumed_and_followed(self):
        existing = job("j9", "paused", size=2 * 1024 ** 3)
        existing.update(repo_id="o/m-GGUF", filename="m-Q4_K_M.gguf")
        fs = FakeService(["window"], added=[], queue=[existing],
                         events=[{"type": "queue", "jobs": [dict(existing, state="done")]}])
        self.fake(fs)
        code, out, _ = self.run_cli("download", "o/m-GGUF", "Q4_K_M", "--wait", "--json")
        self.assertEqual(code, 0)
        self.assertIn(("resume", {"ids": ["j9"]}), fs.sent)
        lines = [json.loads(x) for x in out.splitlines() if x.strip()]
        self.assertEqual(lines[-1], {"type": "result", "jobs": {"j9": "done"}})

    def test_running_duplicate_reports_its_id(self):
        existing = job("j9", "running")
        existing.update(repo_id="o/m-GGUF", filename="m-Q4_K_M.gguf")
        fs = self.fake(FakeService(["window"], added=[], queue=[existing]))
        code, data = self.run_json("download", "o/m-GGUF", "Q4_K_M")
        self.assertEqual(code, 0)
        self.assertEqual(data["existing"], ["j9"])
        self.assertFalse(any(c == "resume" for c, _ in fs.sent))


class HandoverBroadcastTest(unittest.TestCase):
    """Important 6: other terminals following a --here session's jobs ride out a hand-over."""

    def test_follower_settles_after_handover_event(self):
        class FS:
            def request(self, cmd, args=None, timeout=5.0):
                return {"jobs": [job("a", "running")]} if cmd == "queue" else {"role": "window"}

            def follow(self, timeout=5.0):
                yield {"type": "following"}
                yield {"type": "handover", "ids": ["a"]}
                yield {"type": "queue", "jobs": [job("a", "paused")]}
                yield {"type": "queue", "jobs": [job("a", "running")]}
                yield {"type": "queue", "jobs": [job("a", "done")]}
        fs = FS()
        with mock.patch.object(service, "request", fs.request), mock.patch.object(service, "follow", fs.follow):
            self.assertEqual(session.follow_ids(_Out(), ["a"]), 0)


class LoginStdinTest(CliTestBase):
    """Important 7: a silent stdin pipe must not hang `login` when HF_TOKEN is set."""

    def test_silent_stdin_falls_back_to_env(self):
        class Silent(io.StringIO):
            def isatty(self):
                return False

            def readline(self, *a):
                time.sleep(30)
                return ""
        box = {}
        with mock.patch.object(cli_inspect, "STDIN_WAIT", 0.3), \
             mock.patch.dict(os.environ, {"HF_TOKEN": "hf_env"}), \
             mock.patch.object(account, "login", return_value={"user": "u"}) as lg, \
             mock.patch.object(sys, "stdin", Silent()):
            t = threading.Thread(target=lambda: box.setdefault("r", self.run_cli("login", "--json")), daemon=True)
            t.start()
            t.join(5)
        self.assertFalse(t.is_alive(), "login hung on a silent stdin")
        lg.assert_called_once_with("hf_env")

    def test_no_stdin_at_all(self):
        from cli import main as cli_main
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"HF_TOKEN": ""}), mock.patch.object(sys, "stdin", None),              mock.patch.object(sys, "stdout", out), mock.patch.object(sys, "stderr", err):
            code = cli_main.run(["login", "--json"])
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out.getvalue())["error"]["code"], "no_token")


class RmSafetyTest(CliTestBase):
    """Important 8: rm refuses when Windows would delete permanently instead of recycling."""

    def model(self, size=100):
        p = os.path.join(self.tmp, "big.gguf")
        with open(p, "wb") as f:
            f.write(b"\0" * size)
        return p

    def test_refuses_when_bin_is_too_small(self):
        p = self.model(3 * 1024 * 1024)
        with mock.patch.object(store, "_drive_type", return_value=3), \
             mock.patch.object(store, "_bin_settings", return_value={"NukeOnDelete": 0, "MaxCapacity": 2}), \
             mock.patch.object(store, "recycle") as rec:
            code, data = self.run_json("rm", p, "--yes")
        self.assertEqual(code, 1)
        self.assertEqual(data["error"]["code"], "no_recycle_bin")
        rec.assert_not_called()

    def test_refuses_on_network_or_removable_drive(self):
        p = self.model()
        with mock.patch.object(store, "_drive_type", return_value=4), mock.patch.object(store, "recycle") as rec:
            self.assertEqual(self.run_json("rm", p, "--yes")[0], 1)
        rec.assert_not_called()

    def test_refuses_when_bin_is_off(self):
        p = self.model()
        with mock.patch.object(store, "_drive_type", return_value=3), \
             mock.patch.object(store, "_bin_settings", return_value={"NukeOnDelete": 1}):
            self.assertEqual(self.run_json("rm", p, "--yes")[0], 1)

    def test_recycles_when_it_fits(self):
        p = self.model()
        with mock.patch.object(store, "_drive_type", return_value=3), \
             mock.patch.object(store, "_bin_settings", return_value={"MaxCapacity": 50000}), \
             mock.patch.object(store, "recycle", return_value=True) as rec:
            self.assertEqual(self.run_json("rm", p, "--yes")[0], 0)
        rec.assert_called_once()


class RegradedMinorsTest(CliTestBase):
    def test_concurrent_settings_writes_never_corrupt(self):
        errors = []

        def writer(n):
            try:
                for i in range(40):
                    store.update_settings({"context": 1000 + n * 100 + i})
            except Exception as e:
                errors.append(e)
        ts = [threading.Thread(target=writer, args=(n,)) for n in range(4)]
        with mock.patch.object(store, "_lock", threading.RLock()):   # stands in for separate processes
            pass
        real_lock = store._lock
        try:
            store._lock = _NoLock()       # two processes don't share a lock
            for t in ts:
                t.start()
            for t in ts:
                t.join(20)
        finally:
            store._lock = real_lock
        self.assertEqual(errors, [])
        with open(os.path.join(self.tmp, "settings.json"), encoding="utf-8") as f:
            json.load(f)                  # still valid JSON

    def test_progress_tolerates_ids_added_meanwhile(self):
        class GrowSet(set):
            def __iter__(self):
                it = super().__iter__()
                first = next(it)
                self.add("b")                # another terminal's add lands mid-iteration
                yield first
                yield from it
        prog = session.Progress(_Out(), GrowSet({"a", "c"}))
        prog.update([job("a", "running"), job("c", "running")])

    def test_error_after_stream_is_one_line(self):
        buf = io.StringIO()
        with mock.patch.object(sys, "stdout", buf):
            o = render.Out(True)
            o.event({"type": "progress"})
            o.error("x", "boom")
        lines = buf.getvalue().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(json.loads(lines[1])["error"]["code"], "x")


class _NoLock:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


if __name__ == "__main__":
    unittest.main()
