"""The GGUF header says whether a file declares a decision head (keys from real files, 2026-12-18)."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

from core import check, gguf  # noqa: E402

CLEF = {"general.architecture": "clef", "clef.block_count": 4, "clef.attention.head_count": 2,
        "clef.embedding_length": 64, "clef.decision.type": "clef", "clef.decision.block_count": 4}
LFM2 = {"general.architecture": "lfm2", "lfm2.block_count": 30, "lfm2.attention.head_count": 32,
        "lfm2.embedding_length": 2048, "lfm2.decision.type": "lfm2-d1"}
QWEN3 = {"general.architecture": "qwen3", "qwen3.block_count": 28, "qwen3.attention.head_count": 16,
         "qwen3.embedding_length": 2048}


class DecisionHeadTest(unittest.TestCase):
    def test_clef_declares_its_head(self):
        self.assertEqual(gguf.model_shape(CLEF)["decision_head"], "clef")

    def test_lfm2_d1_declares_its_head(self):
        self.assertEqual(gguf.model_shape(LFM2)["decision_head"], "lfm2-d1")

    def test_decision_keys_without_a_type_still_count(self):
        meta = {k: v for k, v in CLEF.items() if k != "clef.decision.type"}
        self.assertEqual(gguf.model_shape(meta)["decision_head"], "yes")

    def test_plain_architecture_has_none(self):
        # Bosun v3.1 (qwen3) and Torchcast Decision (qwen35) GGUFs: weights only, no head in the file.
        self.assertEqual(gguf.model_shape(QWEN3)["decision_head"], "")

    def test_other_architectures_keys_do_not_count(self):
        meta = dict(QWEN3, **{"clef.decision.type": "clef"})
        self.assertEqual(gguf.model_shape(meta)["decision_head"], "")

    def test_head_type_is_cleaned(self):
        meta = dict(CLEF, **{"clef.decision.type": "\x1b[31mclef\x1b[0m" + "x" * 200})
        head = gguf.model_shape(meta)["decision_head"]
        self.assertNotIn("\x1b", head)
        self.assertLessEqual(len(head), 64)
        self.assertTrue(head.startswith("31mclef"))
        self.assertEqual(gguf.model_shape(dict(CLEF, **{"clef.decision.type": "\x1b\x07"}))["decision_head"], "yes")

    def test_old_cached_shape_used_when_reread_fails(self):
        old = {"layers": 28, "architecture": "qwen3"}
        with mock.patch.object(check.store, "cached_shape", return_value=old), \
             mock.patch.object(check.gguf, "read_metadata", side_effect=OSError("offline")):
            s = check.shape_for("o/m-GGUF", "m.gguf")
        self.assertEqual(s, old)
        self.assertIsNone(check.decision_note(["decision"], s))   # unknown, not "no head"

    def test_nothing_cached_and_offline_still_raises(self):
        with mock.patch.object(check.store, "cached_shape", return_value=None), \
             mock.patch.object(check.gguf, "read_metadata", side_effect=OSError("offline")):
            with self.assertRaises(OSError):
                check.shape_for("o/m-GGUF", "m.gguf")

    def test_decision_models_have_a_context_cache(self):
        self.assertTrue(check.is_chat(["decision"]))
        self.assertTrue(check.is_chat(["decision", "vision"]))

    def test_note_copy(self):
        self.assertEqual(check.decision_note(["decision"], {"decision_head": "clef"}), "Declares a decision head (clef)")
        self.assertEqual(check.decision_note(["decision"], {"decision_head": "yes"}), "Declares a decision head")
        self.assertEqual(check.decision_note(["decision", "vision"], {"decision_head": ""}),
                         "No decision head in this file: check the model card for how to run it")
        self.assertIsNone(check.decision_note(["text"], {"decision_head": "clef"}))
        self.assertIsNone(check.decision_note(["decision"], None))        # header not read
        self.assertIsNone(check.decision_note(["decision"], {"layers": 4}))  # unknown, never "none"

    def test_shape_cached_before_decision_heads_is_read_again(self):
        old = {"layers": 28, "architecture": "qwen3"}   # cached by Capstan 1.6.0: no decision_head key
        with mock.patch.object(check.store, "cached_shape", return_value=old), \
             mock.patch.object(check.store, "cache_shape") as cache, \
             mock.patch.object(check.gguf, "read_metadata", return_value=CLEF) as read:
            s = check.shape_for("ggml-org/Clef-Flash-GGUF", "Clef-Flash-Q4_K_M.gguf")
        read.assert_called_once()
        cache.assert_called_once()
        self.assertEqual(s["decision_head"], "clef")

    def test_current_cached_shape_is_used(self):
        cur = {"layers": 28, "architecture": "qwen3", "decision_head": ""}
        with mock.patch.object(check.store, "cached_shape", return_value=cur), \
             mock.patch.object(check.gguf, "read_metadata") as read:
            s = check.shape_for("Hanno-Labs/bosun-v3.1-1.7b-GGUF", "bosun-v3.1-1.7b-Q5_K_M.gguf")
        read.assert_not_called()
        self.assertEqual(s, cur)


if __name__ == "__main__":
    unittest.main()
