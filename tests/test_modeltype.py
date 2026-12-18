import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

from core.modeltype import BUCKET_PIPELINES, BUCKET_TAGS, BUCKETS, classify  # noqa: E402


class ClassifyTest(unittest.TestCase):
    def test_untagged_chat_model_with_mmproj_is_text_and_vision(self):
        r = classify(None, ["gguf", "conversational"], ["Qwen3.8-27B-Q4_K_M.gguf", "mmproj-F16.gguf"])
        self.assertEqual(r["types"], ["text", "vision"])
        self.assertTrue({"text", "vision"} <= set(r["buckets"]))
        self.assertTrue(r["vision_projector"])

    def test_music_tag(self):
        r = classify(None, ["gguf", "music-generation", "text-to-music"], ["yue2.gguf"])
        self.assertEqual(r["types"], ["music"])
        self.assertEqual(r["buckets"], ["audio"])

    def test_audio_mmproj_is_not_vision(self):
        r = classify(None, ["gguf", "audio", "speech", "conversational"], ["LFM2.5-Audio.gguf", "mmproj-audio.gguf"])
        self.assertNotIn("vision", r["types"])
        self.assertNotIn("vision", r["buckets"])
        self.assertFalse(r["vision_projector"])

    def test_vision_label_without_projector(self):
        r = classify("image-text-to-text", ["gguf"], ["model-Q4_K_M.gguf"])
        self.assertIn("vision_no_proj", r["types"])
        self.assertNotIn("vision", r["types"])
        self.assertIn("vision", r["buckets"])

    def test_nothing_known_is_unlabeled(self):
        r = classify(None, ["gguf"], [])
        self.assertEqual(r["types"], ["unlabeled"])
        self.assertEqual(r["buckets"], [])

    def test_embeddings(self):
        r = classify(None, ["gguf", "feature-extraction"], [])
        self.assertEqual(r["types"], ["embeddings"])
        self.assertEqual(r["buckets"], ["embeddings"])

    def test_video_generation(self):
        r = classify("image-text-to-video", ["gguf"], [])
        self.assertEqual(r["types"], ["video_gen"])
        self.assertEqual(r["buckets"], ["video"])

    def test_multimodal_tag_on_a_generator_is_not_vision(self):
        r = classify("image-text-to-video", ["multimodal", "video-generation"], ["minimax-h3-Q4_K_M.gguf"])
        self.assertEqual(r["types"], ["video_gen"])
        self.assertEqual(r["buckets"], ["video"])

    def test_text_to_audio_is_not_speech(self):
        r = classify("text-to-audio", ["gguf"], ["moss-soundeffect-Q8_0.gguf"])
        self.assertEqual(r["types"], ["audio_gen"])
        self.assertEqual(r["buckets"], ["audio"])

    def test_music_wins_over_generic_audio_generation(self):
        r = classify("text-to-audio", ["music-generation"], [])
        self.assertEqual(r["types"], ["music"])

    def test_tags_do_not_add_other_families_to_an_official_label(self):
        # GLM-5.3-Flash-Maya: text-generation with a stray feature-extraction tag
        r = classify("text-generation", ["feature-extraction", "conversational"], ["m.gguf"])
        self.assertEqual(r["types"], ["text"])
        self.assertNotIn("embeddings", r["buckets"])
        # parakeet: speech recognition with a feature-extraction tag
        r = classify("automatic-speech-recognition", ["feature-extraction"], [])
        self.assertEqual(r["types"], ["stt"])

    def test_image_generator_with_text_encoder_mmproj_is_only_image_gen(self):
        # Qwen-Image style repo: text-to-image, chat-ish tags, ships an mmproj text encoder
        r = classify("text-to-image", ["conversational", "vision"], ["qwen-image-Q4_K_M.gguf", "mmproj-F16.gguf"])
        self.assertEqual(r["types"], ["image_gen"])
        self.assertEqual(r["buckets"], ["image"])
        self.assertFalse(r["vision_projector"])

    def test_untagged_generator_with_mmproj_is_not_vision(self):
        r = classify(None, ["text-to-image"], ["z-image-Q4.gguf", "mmproj.gguf"])
        self.assertEqual(r["types"], ["image_gen"])

    def test_any_to_any_is_omni(self):
        r = classify("any-to-any", ["gguf"], [])
        self.assertIn("omni", r["types"])
        self.assertTrue({"text", "vision"} <= set(r["buckets"]))

    def test_official_text_label(self):
        r = classify("text-generation", ["gguf", "conversational"], ["m.gguf"])
        self.assertEqual(r["types"], ["text"])
        self.assertEqual(r["buckets"], ["text"])

    def test_generic_audio_badge_dropped_when_specific_one_exists(self):
        r = classify("text-to-speech", ["automatic-speech-recognition", "audio-to-audio", "speech"], [])
        self.assertEqual(r["types"], ["stt", "tts"])

    def test_speech_both_ways(self):
        r = classify("text-to-speech", ["automatic-speech-recognition"], [])
        self.assertEqual(r["types"], ["stt", "tts"])
        self.assertEqual(r["buckets"], ["audio"])

    def test_bucket_pipelines_cover_every_filter(self):
        for b in ("text", "vision", "audio", "image", "video", "embeddings"):
            self.assertTrue(BUCKET_PIPELINES[b], b)


class DecisionTest(unittest.TestCase):
    """Tags copied from the live Hub on 2026-12-18."""

    def test_clef_flash_ggml_is_decision_and_vision(self):
        r = classify("image-text-to-text",
                     ["gguf", "quantized", "decision-model", "image-text-to-text", "endpoints_compatible", "conversational"],
                     ["Clef-Flash-Q4_K_M.gguf", "mmproj-Clef-Flash-Q8_0.gguf"], "ggml-org/Clef-Flash-GGUF")
        self.assertEqual(r["types"], ["decision", "vision"])
        self.assertEqual(r["buckets"], ["vision", "decision"])
        self.assertNotIn("text", r["buckets"])
        self.assertTrue(r["vision_projector"])

    def test_bosun_gguf_is_decision_only(self):
        r = classify(None, ["gguf", "bosun", "decision-model", "typed-decisions", "qwen3", "en",
                            "endpoints_compatible", "conversational"],
                     ["bosun-v3.1-1.7b-Q5_K_M.gguf", "serving.json"], "Hanno-Labs/bosun-v3.1-1.7b-GGUF")
        self.assertEqual(r["types"], ["decision"])
        self.assertEqual(r["buckets"], ["decision"])

    def test_tag_is_case_insensitive(self):
        r = classify(None, ["GGUF", "Decision-Model"], ["m.gguf"])
        self.assertEqual(r["types"], ["decision"])

    def test_torchcast_by_name_and_tag(self):
        # No decision-model tag on any Torchcast repo: the name plus typed-decisions catch it.
        r = classify(None, ["transformers", "gguf", "typed-decisions", "jevbench", "en", "endpoints_compatible",
                            "conversational"],
                     ["torchcast-decision-4b.Q4_K_M.gguf", "torchcast-decision-4b.mmproj-Q8_0.gguf"],
                     "mradermacher/torchcast-decision-4b-GGUF")
        self.assertEqual(r["types"], ["decision", "vision"])
        self.assertIn("decision", r["buckets"])

    def test_audio_decision_drops_speech_to_text(self):
        # LiquidAI d1-Omni-2B-GGUF: audio in, probabilities out; it doesn't transcribe.
        r = classify("audio-text-to-text", ["gguf", "liquid", "decision", "classification", "system-one", "multimodal",
                                            "audio", "decision-model", "llama.cpp", "audio-text-to-text"],
                     ["d1-Omni-2B-Q4_K_M.gguf"], "LiquidAI/d1-Omni-2B-GGUF")
        self.assertEqual(r["types"], ["decision"])
        self.assertEqual(r["buckets"], ["decision"])

    def test_chat_models_with_decision_tags_stay_text(self):
        cases = {
            "mradermacher/Qwen3.8-27B-Perplexing-Pegasus-Heretic-GGUF":
                ["transformers", "gguf", "heretic", "abliterated", "qwen3_5", "typed-decisions", "mtp", "systemone",
                 "conversational", "multimodal"],
            "mradermacher/Darwin-27B-RSI-GGUF":
                ["transformers", "gguf", "darwin", "decision-index", "typed-decisions", "conversational"],
            "mradermacher/clairic-GGUF":
                ["transformers", "gguf", "clairic", "cloudflare", "systemone", "multimodal", "structured-output",
                 "conversational"],
            "SargeDev/Arete-27B-Uncensored-V2-GGUF":
                ["gguf", "abliterated", "uncensored", "qwen3.8", "decision", "endpoints_compatible", "conversational"],
        }
        for name, tags in cases.items():
            with self.subTest(name):
                r = classify(None, tags, ["m-Q4_K_M.gguf"], name)
                self.assertNotIn("decision", r["types"])
                self.assertNotIn("decision", r["buckets"])
                self.assertIn("text", r["types"])

    def test_decision_name_without_decision_tag_is_not_decision(self):
        r = classify(None, ["gguf", "conversational"], ["m.gguf"], "someone/decision-tree-helper-GGUF")
        self.assertEqual(r["types"], ["text"])

    def test_undecided_and_indecision_are_not_decision_names(self):
        for name in ("x/Undecided-Chat-7B-GGUF", "x/Indecision-13B-GGUF"):
            with self.subTest(name):
                r = classify(None, ["gguf", "decision", "conversational"], ["a.gguf"], name)
                self.assertNotIn("decision", r["types"])
        for name in ("n/Nexus-SmallDecision-26B-GGUF", "t/ThoxDecide-0.6B", "u/voidx-decider-12b-GGUF"):
            with self.subTest(name):
                r = classify(None, ["gguf", "system-one"], ["a.gguf"], name)
                self.assertIn("decision", r["types"])

    def test_official_generator_label_beats_the_tag(self):
        r = classify("text-to-image", ["decision-model"], ["a.gguf"])
        self.assertEqual(r["types"], ["image_gen"])

    def test_tag_only_generator_signal_yields_to_decision(self):
        # A Clef-Omni style port: decision-model plus a stray text-to-audio tag, no pipeline.
        r = classify(None, ["gguf", "decision-model", "text-to-audio", "multimodal"], ["clef-omni-Q4_K_M.gguf"])
        self.assertEqual(r["types"], ["decision"])

    def test_owner_name_does_not_count(self):
        r = classify(None, ["gguf", "typed-decisions", "conversational"], ["m.gguf"], "decision-labs/chatty-7B-GGUF")
        self.assertNotIn("decision", r["types"])

    def test_decision_bucket_and_tag_query(self):
        self.assertIn("decision", BUCKETS)
        self.assertEqual(BUCKET_TAGS["decision"], ["decision-model"])


if __name__ == "__main__":
    unittest.main()
