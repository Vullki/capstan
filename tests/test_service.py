"""1.6.0: the queue-owner pipe (core/service.py)."""
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import uuid
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

from core import service, store  # noqa: E402


class ServiceTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.p = [mock.patch.object(store, "DATA_DIR", self.tmp),
                  mock.patch.dict(os.environ, {"CAPSTAN_PIPE": r"\\.\pipe\capstan-test-" + uuid.uuid4().hex[:12]})]
        for p in self.p:
            p.start()
        self.owners = []

    def tearDown(self):
        for o in self.owners:
            o.stop()
        for p in self.p:
            p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def owner(self, role="window", handlers=None):
        o = service.Owner(role, handlers or {})
        self.owners.append(o)
        return o


class ServiceTest(ServiceTestBase):
    def test_request_without_owner_returns_none(self):
        self.assertIsNone(service.request("ping"))

    def test_round_trip(self):
        self.assertTrue(self.owner(handlers={"echo": lambda a: {"got": a}}).start())
        self.assertEqual(service.request("echo", {"x": 1}), {"got": {"x": 1}})

    def test_ping_reports_role_and_protocol(self):
        self.assertTrue(self.owner(role="cli").start())
        r = service.request("ping")
        self.assertEqual(r["role"], "cli")
        self.assertEqual(r["protocol"], service.PROTOCOL)
        self.assertIn("version", r)

    def test_second_owner_cannot_bind(self):
        self.assertTrue(self.owner().start())
        self.assertFalse(self.owner().start())

    def test_unknown_command_is_an_error_reply(self):
        self.assertTrue(self.owner().start())
        self.assertEqual(service.request("nope")["error"]["code"], "unknown_command")

    def test_handler_exception_becomes_error_reply(self):
        def boom(_):
            raise RuntimeError("bad")
        self.assertTrue(self.owner(handlers={"boom": boom, "ok": lambda a: {"ok": True}}).start())
        self.assertEqual(service.request("boom")["error"]["code"], "internal")
        self.assertEqual(service.request("ok"), {"ok": True})   # still serving

    def test_follow_receives_broadcast(self):
        o = self.owner()
        self.assertTrue(o.start())
        got, ready = [], threading.Event()

        def follower():
            for ev in service.follow():
                if ev.get("type") == "following":
                    ready.set()
                    continue
                got.append(ev)
        t = threading.Thread(target=follower, daemon=True)
        t.start()
        self.assertTrue(ready.wait(5))
        o.broadcast({"type": "queue", "jobs": []})
        deadline = time.monotonic() + 5
        while not got and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(got, [{"type": "queue", "jobs": []}])
        o.stop()
        t.join(5)
        self.assertFalse(t.is_alive())   # the stream ends when the owner stops

    def test_wrong_key_fails_fast(self):
        self.assertTrue(self.owner().start())
        with open(service.key_path(), "wb") as f:
            f.write(os.urandom(32))
        t0 = time.monotonic()
        with self.assertRaises(service.ServiceError) as cm:
            service.request("ping")
        self.assertEqual(cm.exception.code, "key_mismatch")
        self.assertLess(time.monotonic() - t0, 5)

    def test_owner_can_stop_and_rebind(self):
        o = self.owner()
        self.assertTrue(o.start())
        o.stop()
        self.assertIsNone(service.request("ping"))
        self.assertTrue(self.owner().start())

    def test_key_created_once_under_a_race(self):
        keys, barrier = [], threading.Barrier(8)

        def grab():
            barrier.wait()
            keys.append(service.load_key())
        ts = [threading.Thread(target=grab) for _ in range(8)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(5)
        self.assertEqual(len(set(keys)), 1)
        self.assertEqual(len(keys[0]), 32)

    def test_pipe_name_has_build_kind(self):
        with mock.patch.dict(os.environ, {"CAPSTAN_PIPE": ""}):
            self.assertIn(r"\\.\pipe\capstan-store-", service.pipe_name("store"))
            self.assertNotEqual(service.pipe_name("store"), service.pipe_name("installer"))


if __name__ == "__main__":
    unittest.main()
