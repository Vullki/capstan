"""Decision models in search (Hub tag query) and on the repo page (base-model lookup)."""
import os
import sys
import unittest
from types import SimpleNamespace as NS
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

from core import hub  # noqa: E402


def model(id_, tags, pipeline=None, files=("m-Q4_K_M.gguf",)):
    return NS(id=id_, tags=list(tags), pipeline_tag=pipeline, downloads=10, likes=1, last_modified=None,
              trending_score=0, gated=False, siblings=[NS(rfilename=f) for f in files])


class FakeApi:
    def __init__(self, models=(), infos=None):
        self.models, self.infos, self.calls, self.info_calls = list(models), infos or {}, [], []

    def list_models(self, **kw):
        self.calls.append(kw)
        f = kw.get("filter")
        want = set(f) if isinstance(f, list) else ({f} if f else set())
        return [m for m in self.models if want <= set(m.tags)]

    def model_info(self, repo_id, **kw):
        self.info_calls.append(repo_id)
        v = self.infos[repo_id]
        if isinstance(v, Exception):
            raise v
        return v


def info(id_, tags, base=None, pipeline=None):
    return NS(id=id_, tags=list(tags), pipeline_tag=pipeline,
              card_data=NS(base_model=base) if base else None)


class SearchTest(unittest.TestCase):
    def test_decision_filter_queries_hub_by_tag(self):
        fake = FakeApi([model("ggml-org/Clef-Flash-GGUF", ["gguf", "decision-model", "conversational"]),
                        model("unsloth/Qwen3.8-27B-GGUF", ["gguf", "conversational"])])
        with mock.patch.object(hub, "api", fake):
            rows = hub.search("", type_filter="decision")
        self.assertIn(["gguf", "decision-model"], [c.get("filter") for c in fake.calls])
        self.assertEqual([r["id"] for r in rows], ["ggml-org/Clef-Flash-GGUF"])

    def test_tag_query_without_gguf_only(self):
        fake = FakeApi([model("litillabs/arbit-1.7b", ["transformers", "decision-model"], files=("model.safetensors",))])
        with mock.patch.object(hub, "api", fake):
            rows = hub.search("", gguf_only=False, type_filter="decision")
        self.assertIn("decision-model", [c.get("filter") for c in fake.calls])
        self.assertEqual([r["id"] for r in rows], ["litillabs/arbit-1.7b"])

    def test_row_uses_repo_name(self):
        fake = FakeApi([model("mradermacher/torchcast-decision-4b-GGUF", ["gguf", "typed-decisions", "jevbench"])])
        with mock.patch.object(hub, "api", fake):
            rows = hub.search("torchcast")
        self.assertIn("decision", rows[0]["types"])


class RepoKindTest(unittest.TestCase):
    def test_follows_base_two_hops(self):
        fake = FakeApi(infos={
            "saidutta69/clef-flash-heretic": info("saidutta69/clef-flash-heretic", ["clef", "systemone"],
                                                  base="Cloudflare/clef-flash"),
            "Cloudflare/clef-flash": info("Cloudflare/clef-flash", ["decision-model", "systemone"]),
        })
        own = info("mradermacher/clef-flash-heretic-GGUF", ["gguf", "systemone", "conversational"],
                   base="saidutta69/clef-flash-heretic")
        with mock.patch.object(hub, "api", fake):
            kind = hub.repo_kind(own, ["clef-flash-heretic.Q4_K_M.gguf"])
        self.assertIn("decision", kind["types"])
        self.assertNotIn("text", kind["types"])

    def test_no_lookup_without_decision_tags(self):
        fake = FakeApi()
        own = info("unsloth/Qwen3.8-27B-GGUF", ["gguf", "conversational"], base="Qwen/Qwen3.8-27B")
        with mock.patch.object(hub, "api", fake):
            kind = hub.repo_kind(own, ["q-Q4_K_M.gguf"])
        self.assertEqual(fake.info_calls, [])
        self.assertEqual(kind["types"], ["text"])

    def test_no_lookup_when_already_decision(self):
        fake = FakeApi()
        own = info("ggml-org/Clef-Flash-GGUF", ["gguf", "decision-model", "systemone"], base="Cloudflare/clef-flash")
        with mock.patch.object(hub, "api", fake):
            kind = hub.repo_kind(own, ["c.gguf"])
        self.assertEqual(fake.info_calls, [])
        self.assertEqual(kind["types"], ["decision"])

    def test_chat_base_chain_stays_text(self):
        fake = FakeApi(infos={
            "FINAL-Bench/Darwin-27B-RSI": info("FINAL-Bench/Darwin-27B-RSI", ["decision-index"],
                                               base="FINAL-Bench/Darwin-27B-Opus"),
            "FINAL-Bench/Darwin-27B-Opus": info("FINAL-Bench/Darwin-27B-Opus", ["conversational"]),
        })
        own = info("mradermacher/Darwin-27B-RSI-GGUF", ["gguf", "decision-index", "typed-decisions", "conversational"],
                   base="FINAL-Bench/Darwin-27B-RSI")
        with mock.patch.object(hub, "api", fake):
            kind = hub.repo_kind(own, ["d.gguf"])
        self.assertEqual(kind["types"], ["text"])
        self.assertLessEqual(len(fake.info_calls), 2)

    def test_hop_keeps_labels_borrowed_from_the_base_and_reuses_it(self):
        fake = FakeApi(infos={
            "a/mid": info("a/mid", ["systemone"], base="Cloudflare/clef-flash", pipeline="image-text-to-text"),
            "Cloudflare/clef-flash": info("Cloudflare/clef-flash", ["decision-model"]),
        })
        own = info("x/thing-GGUF", ["gguf", "systemone"], base="a/mid")
        with mock.patch.object(hub, "api", fake):
            kind = hub.repo_kind(own, ["thing-Q4_K_M.gguf"])
        self.assertEqual(kind["types"], ["decision", "vision_no_proj"])
        self.assertEqual(fake.info_calls, ["a/mid", "Cloudflare/clef-flash"])

    def test_borrowed_base_tags_do_not_meet_the_repos_own_name(self):
        fake = FakeApi(infos={"b/Arete": info("b/Arete", ["decision", "conversational"])})
        own = info("x/Decision-Helper-7B-GGUF", ["gguf"], base="b/Arete")
        with mock.patch.object(hub, "api", fake):
            kind = hub.repo_kind(own, ["d.gguf"])
        self.assertNotIn("decision", kind["types"])

    def test_base_lookup_failure_keeps_own_kind(self):
        fake = FakeApi(infos={"gone/base": RuntimeError("offline")})
        own = info("x/thing-GGUF", ["gguf", "systemone", "conversational"], base="gone/base")
        with mock.patch.object(hub, "api", fake):
            kind = hub.repo_kind(own, ["t.gguf"])
        self.assertEqual(kind["types"], ["text"])


if __name__ == "__main__":
    unittest.main()
