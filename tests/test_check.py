"""1.6.0: the model check the window and the CLI share (core/check.py)."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

from core import check, hub, machine  # noqa: E402

GB = 1024 ** 3


def row(name, size, parts=1, mmproj=False):
    if parts > 1:
        files = [{"path": name.replace(".gguf", f"-0000{i}-of-0000{parts}.gguf"), "size": size // parts, "sha256": None}
                 for i in range(1, parts + 1)]
    else:
        files = [{"path": name, "size": size, "sha256": "a" * 64}]
    return {"key": name, "files": files, "size": size, "parts": parts, "name": name,
            "label": name, "quant": None if mmproj else hub.quant_of(name), "folder": "",
            "mmproj": mmproj, "header_file": files[0]["path"]}


def fake_repo(vision=True):
    gguf = [row("model-Q4_K_M.gguf", 4 * GB, parts=2), row("model-Q4_K_S.gguf", 3 * GB),
            row("model-Q8_0.gguf", 8 * GB)]
    if vision:
        gguf += [row("mmproj-model-bf16.gguf", 900 * 1024 ** 2, mmproj=True),
                 row("mmproj-model-f16.gguf", 880 * 1024 ** 2, mmproj=True)]
    return {"repo_id": "o/model-GGUF", "revision": None, "types": ["vision"] if vision else ["text"],
            "vision_projector": vision, "gguf": gguf, "other": []}


class PickFilesTest(unittest.TestCase):
    def test_pick_exact_quant_takes_all_parts(self):
        r = check.pick_files(fake_repo(vision=False), "q4_k_m")
        self.assertEqual(r["quant"], "Q4_K_M")
        self.assertEqual(len(r["files"]), 2)
        self.assertEqual(r["size"], 4 * GB)

    def test_ambiguous_quant_lists_choices(self):
        r = check.pick_files(fake_repo(), "Q4")
        self.assertEqual(r["error"]["code"], "ambiguous")
        self.assertEqual(r["error"]["choices"], ["Q4_K_M", "Q4_K_S"])

    def test_unknown_quant_not_found(self):
        r = check.pick_files(fake_repo(), "IQ2_XS")
        self.assertEqual(r["error"]["code"], "not_found")
        self.assertEqual(r["error"]["choices"], ["Q4_K_M", "Q4_K_S", "Q8_0"])

    def test_vision_adds_f16_projector(self):
        r = check.pick_files(fake_repo(), "Q8_0")
        self.assertTrue(r["mmproj_file"].endswith("mmproj-model-f16.gguf"))
        self.assertEqual(r["size"], 8 * GB + 880 * 1024 ** 2)
        self.assertEqual(len(r["files"]), 2)

    def test_mmproj_none_skips(self):
        r = check.pick_files(fake_repo(), "Q8_0", mmproj="none")
        self.assertIsNone(r["mmproj_file"])
        self.assertEqual(len(r["files"]), 1)

    def test_mmproj_named_file(self):
        r = check.pick_files(fake_repo(), "Q8_0", mmproj="mmproj-model-bf16.gguf")
        self.assertTrue(r["mmproj_file"].endswith("bf16.gguf"))

    def test_non_vision_repo_has_no_projector(self):
        self.assertIsNone(check.pick_files(fake_repo(vision=False), "Q8_0")["mmproj_file"])

    def test_file_path_picks_exactly_that_file(self):
        r = check.pick_files(fake_repo(), "model-Q4_K_S.gguf")
        self.assertEqual([f["path"] for f in r["files"]], ["model-Q4_K_S.gguf"])
        self.assertIsNone(r["mmproj_file"])


class IsChatTest(unittest.TestCase):
    def test_is_chat_matches_ui(self):
        self.assertTrue(check.is_chat(None))
        self.assertTrue(check.is_chat([]))
        self.assertFalse(check.is_chat(["image_gen"]))
        self.assertTrue(check.is_chat(["unlabeled", "image_gen"]))
        self.assertTrue(check.is_chat(["vision"]))


class CheckRepoTest(unittest.TestCase):
    def test_check_repo_not_found(self):
        with mock.patch.object(hub, "repo", return_value={"error": "Repo not found. It may be private, or the name is wrong."}):
            r = check.check_repo("o/missing")
        self.assertEqual(r["error"]["code"], "not_found")

    def test_check_repo_gated(self):
        with mock.patch.object(hub, "repo", return_value={"error": "gated", "repo_id": "o/g", "message": "gated…"}):
            r = check.check_repo("o/g")
        self.assertEqual(r["error"]["code"], "gated")

    def test_check_repo_bad_link(self):
        self.assertEqual(check.check_repo("not a repo")["error"]["code"], "bad_target")

    def test_check_repo_gives_every_quant_a_fit(self):
        snap = {"gpu": {"name": "RTX", "total": 12 * GB, "free": 10 * GB}, "ram": {"total": 16 * GB, "available": 8 * GB}, "drives": []}
        shape = {"architecture": "llama", "layers": 32, "layer_kind": ["full"] * 32, "kv_heads": [8] * 32,
                 "k_dim": 128, "v_dim": 128, "context_max": 131072}
        with mock.patch.object(hub, "repo", return_value=fake_repo()), \
             mock.patch.object(machine, "snapshot", return_value=snap), \
             mock.patch.object(check, "shape_for", return_value=shape):
            r = check.check_repo("https://huggingface.co/o/model-GGUF", ctx=8192)
        levels = {q["quant"]: q["fit"]["level"] for q in r["quants"] if not q["mmproj"]}
        self.assertEqual(set(levels), {"Q4_K_M", "Q4_K_S", "Q8_0"})
        self.assertEqual(levels["Q4_K_S"], "fits")
        self.assertTrue(all(q["fit"] is None for q in r["quants"] if q["mmproj"]))
        self.assertEqual(r["ctx"], 8192)
        self.assertNotIn("gguf", r["repo"])


class FolderNameTest(unittest.TestCase):
    def test_folder_name_drops_gguf_suffix(self):
        self.assertEqual(check.folder_name("bartowski/Llama-3.2-3B-Instruct-GGUF"), "Llama-3.2-3B-Instruct")


if __name__ == "__main__":
    unittest.main()
