"""1.6.0 pre-release review: each finding fixed before the release has a test here."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))

from test_cli_queue import GB, DownloadTestBase, FakeService, _Out, job  # noqa: E402
from cli import session  # noqa: E402
from core import check, machine  # noqa: E402


class ClearedDoneJobTest(unittest.TestCase):
    """A finished job cleared from the list during --wait is still done, not cancelled."""

    def test_done_then_cleared_stays_done(self):
        p = session.Progress(_Out(), {"a", "b"})
        p.update([job("a", "done", done=100), job("b", "running")])
        p.update([job("b", "done", done=100)])               # "Clear finished" removed a
        self.assertEqual(p.jobs["a"]["state"], "done")
        self.assertEqual(p.finish(), 0)


class DiskCheckTest(DownloadTestBase):
    """Picking up a paused job only needs its remaining bytes, and isn't counted twice."""

    def test_paused_same_file_needs_only_the_rest(self):
        paused = job("j9", "paused", done=int(1.5 * GB), size=2 * GB)
        paused["filename"] = "m-Q4_K_M.gguf"
        fs = self.fake(FakeService(["window"], added=[], queue=[paused]))
        with mock.patch.object(machine, "free_at", return_value=1 * GB):
            code, data = self.run_json("download", "o/m-GGUF", "Q4_K_M", "--to", "D:\\Models\\m")
        self.assertEqual(code, 0, data)
        self.assertEqual(data["existing"], ["j9"])
        self.assertIn(("resume", {"ids": ["j9"]}), fs.sent)


class PartlyQueuedSplitTest(DownloadTestBase):
    """A split model with one part queued already: that part is resumed and reported too."""

    def test_existing_part_is_resumed_with_the_new_one(self):
        names = ["m-Q4_K_M-00001-of-00002.gguf", "m-Q4_K_M-00002-of-00002.gguf"]
        files = [{"path": n, "size": GB, "sha256": None} for n in names]
        split = {"repo_id": "o/m-GGUF", "revision": None, "types": ["text"], "vision_projector": False,
                 "gguf": [{"key": names[0], "files": files, "size": 2 * GB, "parts": 2, "name": names[0],
                           "label": "Q4_K_M", "quant": "Q4_K_M", "folder": "", "mmproj": False,
                           "header_file": names[0]}], "other": []}
        p1, p2 = job("x1", "paused"), job("x2", "queued")
        p1["filename"], p2["filename"] = names
        fs = self.fake(FakeService(["window"], added=[p2], queue=[p1, p2]))
        with mock.patch.object(check, "load_repo", return_value=split):
            code, data = self.run_json("download", "o/m-GGUF", "Q4_K_M")
        self.assertEqual(code, 0, data)
        self.assertEqual([a["id"] for a in data["added"]], ["x2"])
        self.assertEqual(data["existing"], ["x1"])
        self.assertIn(("resume", {"ids": ["x1"]}), fs.sent)


if __name__ == "__main__":
    unittest.main()
