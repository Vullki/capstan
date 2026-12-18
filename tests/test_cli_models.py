"""1.6.0: `capstan search` and `capstan check`."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))

from clihelp import CliTestBase  # noqa: E402
from core import check, hub  # noqa: E402

GB = 1024 ** 3


def row(rid, gguf=True):
    a, _, n = rid.partition("/")
    return {"id": rid, "author": a, "name": n, "downloads": 10, "likes": 2, "updated": None, "trending": 0,
            "gated": False, "pipeline": "text-generation", "size_class": None, "gguf": gguf,
            "types": ["text"], "buckets": ["text"], "vision_projector": False}


def est(level, need=2 * GB):
    return {"level": level, "need": need, "weights": need // 2, "kv": need // 4, "overhead": need // 4,
            "ctx": 8192, "gpu_layers": 10 if level == "partial" else None, "layers": 32, "approx": False,
            "usable": 20 * GB, "vram_usable": 9 * GB}


def checked(levels):
    return {"repo": {"repo_id": "o/m-GGUF", "types": ["text"]}, "ctx": 8192, "judge": "free", "kv_type": "f16",
            "vram": 10 * GB, "ram": 8 * GB, "gpu": True, "shape": None, "chat": True,
            "quants": [{"key": f"m-{q}.gguf", "quant": q, "label": q, "size": s, "parts": 1, "mmproj": False,
                        "fit": est(lv)} for q, s, lv in levels]}


class SearchTest(CliTestBase):
    def test_search_json_rows(self):
        with mock.patch.object(hub, "search", return_value=[row("o/a-GGUF"), row("o/b-GGUF")]) as s:
            code, data = self.run_json("search", "llama", "3b", "--type", "text", "--limit", "1")
        self.assertEqual(code, 0)
        self.assertEqual([r["id"] for r in data["results"]], ["o/a-GGUF"])
        s.assert_called_once()
        self.assertEqual(s.call_args.args[0], "llama 3b")
        self.assertEqual(s.call_args.kwargs["type_filter"], "text")

    def test_search_fits_caps_header_reads_at_10(self):
        rows = [row(f"o/m{i}-GGUF") for i in range(15)]
        lv = [("Q4_K_M", 2 * GB, "fits"), ("Q8_0", 4 * GB, "fits"), ("F16", 8 * GB, "partial")]
        with mock.patch.object(hub, "search", return_value=rows), \
             mock.patch.object(check, "check_repo", return_value=checked(lv)) as c:
            code, data = self.run_json("search", "m", "--fits")
        self.assertEqual(code, 0)
        self.assertEqual(c.call_count, 10)
        self.assertEqual(data["results"][0]["best_fit"], {"quant": "Q8_0", "size": 4 * GB, "level": "fits"})
        self.assertNotIn("best_fit", data["results"][14])

    def test_offline_is_exit_5(self):
        class ConnectError(OSError):
            pass
        with mock.patch.object(hub, "search", side_effect=ConnectError("getaddrinfo failed")):
            code, out, err = self.run_cli("search", "llama")
        self.assertEqual(code, 5)
        self.assertIn("Hugging Face", err)
        self.assertNotIn("Traceback", out + err)


class CheckTest(CliTestBase):
    def test_check_lists_every_quant_with_level(self):
        lv = [("Q4_K_M", 2 * GB, "fits"), ("Q8_0", 4 * GB, "partial"), ("F32", 16 * GB, "none")]
        with mock.patch.object(check, "check_repo", return_value=checked(lv)) as c:
            code, out, _ = self.run_cli("check", "o/m-GGUF", "--ctx", "4096")
        self.assertEqual(code, 0)
        self.assertEqual(c.call_args.kwargs["ctx"], 4096)
        for word in ("Q4_K_M", "Fits", "Partial", "Won't run"):
            self.assertIn(word, out)

    def test_check_text_shows_decision_head(self):
        for head, words in (("clef", "Declares a decision head (clef)"),
                            ("", "No decision head in this file: check the model card for how to run it")):
            with self.subTest(head=head):
                d = checked([("Q4_K_M", 2 * GB, "fits")])
                d["repo"]["types"] = ["decision"]
                d["shape"] = {"layers": 28, "architecture": "qwen3", "decision_head": head}
                with mock.patch.object(check, "check_repo", return_value=d):
                    code, out, _ = self.run_cli("check", "o/m-GGUF")
                self.assertEqual(code, 0)
                self.assertIn(words, out)

    def test_check_text_no_decision_line_for_chat_models(self):
        d = checked([("Q4_K_M", 2 * GB, "fits")])
        d["shape"] = {"layers": 28, "architecture": "qwen3", "decision_head": ""}
        with mock.patch.object(check, "check_repo", return_value=d):
            _, out, _ = self.run_cli("check", "o/m-GGUF")
        self.assertNotIn("decision head", out)

    def test_check_quant_wont_run_is_4(self):
        with mock.patch.object(check, "check_repo", return_value=checked([("F32", 16 * GB, "none")])):
            self.assertEqual(self.run_json("check", "o/m-GGUF", "--quant", "F32")[0], 4)

    def test_not_found_is_3(self):
        with mock.patch.object(check, "check_repo", return_value={"error": {"code": "not_found", "message": "Repo not found."}}):
            self.assertEqual(self.run_json("check", "o/nope")[0], 3)

    def test_gated_is_5(self):
        with mock.patch.object(check, "check_repo", return_value={"error": {"code": "gated", "message": "gated"}}):
            self.assertEqual(self.run_json("check", "o/g")[0], 5)

    def test_ambiguous_quant_is_2_with_choices(self):
        with mock.patch.object(check, "check_repo", return_value={"error": {"code": "ambiguous", "message": "Q4 matches more than one quant.", "choices": ["Q4_K_M", "Q4_K_S"]}}):
            code, data = self.run_json("check", "o/m", "--quant", "Q4")
        self.assertEqual(code, 2)
        self.assertEqual(data["error"]["choices"], ["Q4_K_M", "Q4_K_S"])

    def test_bare_lists_model_commands(self):
        code, out, _ = self.run_cli()
        self.assertIn("search", out)
        self.assertIn("check", out)


if __name__ == "__main__":
    unittest.main()
