# Decision Model Type Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Capstan badges, filters and fit-checks decision models, and tells from the GGUF header whether a file declares a decision head.

**Architecture:** One new type id `decision` (bucket `decision`) in `core/modeltype.classify`, which gains the repo name as evidence. Search adds a Hub tag query for the Decision filter; the repo page follows `base_model` up to 2 hops. `gguf.model_shape` reports `decision_head`; the UI shows it in the fit note.

**Tech Stack:** Python 3.14 stdlib `unittest`, `huggingface_hub`, vanilla JS UI (`app/ui`).

**Spec:** `docs/superpowers/specs/2026-12-18-decision-model-type-design.md`

## Global Constraints
- No new dependencies; no version bump; no release. CHANGELOG gets an "Unreleased" entry.
- Matching tags and names is case-insensitive.
- Badge label `Decision`, icon `ph-signpost`, tooltip "Returns a probability for each option you give it, instead of chatting". Results noun "decision".
- Header note copy: with a head: `Declares a decision head (<type>)`; without: `No decision head in this file: check the model card for how to run it`.
- Public text credits VULLKI only.
- Tests: `python -m unittest discover -s tests` with Python 3.14 (run from repo root).

## Review Focus
- A chat model carrying `typed-decisions` + `systemone` (Heretic) or `typed-decisions` + `decision-index` (Darwin-27B-RSI) must stay Text. → Task 1 tests.
- A repo named "...decision..." with no decision-flavoured tag stays as today. → Task 1 test.
- A shape cached before this change has no `decision_head`; it must be re-read, not shown as "no head". → Task 3 test.
- Base-model lookup failing (gone, gated, offline) must leave the repo's own classification. → Task 2 test.
- `type_filter: "decision"` from settings or `--type decision` must work end to end (bucket list). → Task 2 test.

---

### Task 1: Classifier rules

**Files:** Modify `app/core/modeltype.py`; Test `tests/test_modeltype.py`

**Interfaces:**
- Produces: `classify(pipeline_tag, tags, files, name: str | None = None) -> dict` (same keys); type id `"decision"`, bucket `"decision"` (last in `BUCKETS`); `DECISION_TAG = "decision-model"`; `DECISION_HINTS: frozenset[str]` (the rule-2 tag list from the spec); `BUCKET_TAGS = {"decision": ["decision-model"]}`.

- [ ] **Step 1: Failing tests** (tags copied from the Hub 2026-12-18), each asserting `types`/`buckets`:
  - `test_clef_flash_ggml_is_decision_and_vision`: `classify("image-text-to-text", [gguf, quantized, decision-model, image-text-to-text, endpoints_compatible, conversational], ["Clef-Flash-Q4_K_M.gguf","mmproj-Clef-Flash-Q8_0.gguf"], "ggml-org/Clef-Flash-GGUF")` → types `["decision","vision"]`, buckets `["vision","decision"]`, `"text"` not in buckets.
  - `test_bosun_gguf_is_decision_only`: pipeline None, tags `[gguf, bosun, decision-model, typed-decisions, qwen3, en, endpoints_compatible, conversational]`, files `["bosun-v3.1-1.7b-Q5_K_M.gguf"]` → `["decision"]`, buckets `["decision"]`.
  - `test_torchcast_by_name_and_tag`: pipeline None, tags `[transformers, gguf, typed-decisions, jevbench, en, endpoints_compatible, conversational]`, files with mmproj, name `mradermacher/torchcast-decision-4b-GGUF` → `["decision","vision"]`.
  - `test_audio_decision_drops_stt`: `"audio-text-to-text"`, tags with `decision-model`, `audio` → `["decision"]`.
  - `test_chat_models_with_decision_tags_stay_text` (subTests): Heretic GGUF tags `[transformers, gguf, heretic, abliterated, qwen3_5, typed-decisions, mtp, systemone, conversational, multimodal]` name `mradermacher/Qwen3.8-27B-Perplexing-Pegasus-Heretic-GGUF`; Darwin `[transformers, gguf, darwin, decision-index, typed-decisions, conversational]` name `mradermacher/Darwin-27B-RSI-GGUF`; clairic `[transformers, gguf, clairic, cloudflare, systemone, multimodal, structured-output, conversational]`; Arete `[gguf, abliterated, uncensored, qwen3.8, decision, endpoints_compatible, conversational]` name `SargeDev/Arete-27B-Uncensored-V2-GGUF` → `"decision"` not in types, `"text"` in types.
  - `test_decision_name_without_decision_tag_is_not_decision`: tags `[gguf, conversational]`, name `x/decision-tree-helper-GGUF` → `["text"]`.
  - `test_buckets_include_decision`: `"decision" in BUCKETS` and `BUCKET_TAGS["decision"] == ["decision-model"]`.
- [ ] **Step 2:** Run `... -m unittest tests.test_modeltype -v`; expect the new tests to fail.
- [ ] **Step 3:** Implement. Decision is set when the tag rule or the name rule (`re.search(r"decision|decide|decider", name part after "/", re.I)` plus a `DECISION_HINTS` tag) holds. When decision: keep only `vision`/`vision_no_proj` from the rest (projector logic unchanged), add `"decision"` first in `_ORDER`; the Text bucket excludes decision models (vision badge still adds the Vision bucket).
- [ ] **Step 4:** Run the full suite; all pass.
- [ ] **Step 5:** Commit `modeltype: Decision type (tag + name rule)`.

### Task 2: Search tag query and repo-page base-model hop

**Files:** Modify `app/core/hub.py`; Test `tests/test_hub_decision.py` (new)

**Interfaces:**
- Consumes: Task 1's `classify(..., name)`, `BUCKET_TAGS`, `DECISION_HINTS`, `DECISION_TAG`.
- Produces: `_query(query, sort, gguf_only, limit, pipeline_tag=None, tag=None)`; `search()` runs one job per `BUCKET_TAGS[type_filter]` tag as well as per pipeline; `repo_kind(info, files)` passes `info.id` as name and, when the result isn't decision and the repo's tags meet `DECISION_HINTS`, follows `base_model` up to 2 hops for `DECISION_TAG`.

- [ ] **Step 1: Failing tests** (patch `hub.api` with a fake whose `list_models(**kw)` records kwargs and returns `SimpleNamespace` models; `model_info(id, expand)` returns from a dict or raises):
  - `test_decision_filter_queries_hub_by_tag`: `hub.search("", type_filter="decision")` makes a call with `filter == ["gguf", "decision-model"]` and returns only rows whose buckets include `decision`.
  - `test_row_uses_repo_name`: a model `mradermacher/torchcast-decision-4b-GGUF` with tags `[gguf, typed-decisions, jevbench]` comes back with `"decision"` in types.
  - `test_repo_kind_follows_base_two_hops`: GGUF `[gguf, systemone, conversational]` base → mid repo `[systemone]` base → `Cloudflare/clef-flash` `[decision-model]` → types include `decision`.
  - `test_repo_kind_no_hop_without_hint_tags`: plain chat repo with a base model: `model_info` never called.
  - `test_repo_kind_base_lookup_failure_keeps_own_kind`: `model_info` raises → own classification kept.
- [ ] **Step 2:** Run, expect failures. **Step 3:** Implement (tag passed as `filter=[gguf, tag]` when gguf_only, else `filter=tag`). **Step 4:** Full suite green. **Step 5:** Commit `hub: Decision filter tag query, base-model hop`.

### Task 3: Decision head from the GGUF header

**Files:** Modify `app/core/gguf.py`, `app/core/check.py`; Test `tests/test_check.py`, `tests/test_decision_head.py` (new)

**Interfaces:**
- Produces: `model_shape(meta)["decision_head"]`: the string value of `<arch>.decision.type`, else `"yes"` if any key starts with `<arch>.decision.`, else `""` (empty = checked, none). `check.CHAT_TYPES` includes `"decision"`. `check.shape_for` re-reads a cached shape that lacks the `decision_head` key.

- [ ] **Step 1: Failing tests:** `model_shape` on a minimal clef meta (`general.architecture=clef`, `clef.block_count=4`, `clef.decision.type=clef`) → `"clef"`; on qwen3 meta → `""`; `check.is_chat(["decision"])` is True; `shape_for` with a stubbed `store.cached_shape` returning a shape without `decision_head` calls `gguf.read_metadata`.
- [ ] **Steps 2-5:** run (fail), implement, full suite green, commit `gguf: report a declared decision head`.

### Task 4: UI, CLI and docs

**Files:** Modify `app/ui/app.js`, `app/ui/index.html`, `app/cli/models.py`, `CHANGELOG.md`, `README.md` (type list, if it has one); Test `tests/test_cli_models.py`

- [ ] **Step 1: Failing test** `test_check_text_shows_decision_head`: `capstan check` text output for a stubbed decision repo whose shape has `decision_head="clef"` contains `Declares a decision head (clef)`; with `""` contains `No decision head in this file`.
- [ ] **Step 2:** Implement: `TYPE_META.decision`, `TYPE_NOUN.decision = 'decision'`, chip `<button data-v="decision"><i class="ph-duotone ph-signpost"></i>Decision</button>` after Embeddings, `isChatModel` includes `decision`; the fit note appends ` · ` + the header copy when `state.repo.types` includes `decision` and the shape is loaded. CLI check text prints the same line. CHANGELOG Unreleased entry.
- [ ] **Step 3:** Full suite green; launch the window on `ggml-org/Clef-Flash-GGUF` and `Hanno-Labs/bosun-v3.1-1.7b-GGUF` (`pythonw main.py --open <link>`, `tools/capture.py`), and the Decision chip search; check the badges and notes on screen.
- [ ] **Step 4:** Commit `ui: Decision badge, chip and decision-head note`.
