# Decision model type (badge + filter chip)

Status: proposal, waiting for approval. Builds on `2026-11-23-model-type-badges-design.md`.

## Why
Decision models don't chat: you give them a situation, a question and the allowed answers,
and they return one probability per answer in a single forward pass (`choice`, `score`,
`noul` yes/no questions). People choosing one for a local assistant open Capstan to check
sizes and find no way to see them. Today Capstan badges them **Text** (+ Vision), which is
wrong: Bosun's own card says "a decision model with a custom readout, not a chat model".

## Goals
- A **Decision** badge on search rows, link cards and the repo page.
- A **Decision** chip in the type filter, and `capstan search --type decision`.
- Fit checks keep working (they already do: see facts).

## Non-goals / anti-goals
- No false positives: a chat model that merely carries a decision-flavoured tag must not
  turn into a Decision model. Missing a few unlabeled decision models is better than that.
- No guessing dressed as fact: what we can't tell stays as it is today.
- No new dependencies, no extra network cost in search.

## Facts (checked on the live Hub, 2026-12-18)
- Hugging Face has **no decision pipeline tag** (`/api/tasks` has nothing like it). Decision
  models carry `image-text-to-text`, `text-classification`, `zero-shot-classification`,
  `text-generation` or no pipeline at all.
- The ecosystem uses a **`decision-model` tag**: 1,000+ repos, including Cloudflare's own
  `clef-flash`, ggml-org's official GGUFs (`Clef-Flash-GGUF`, `Clef-GGUF`, `Kev-4B-GGUF`,
  `Laya-GGUF`) and `Hanno-Labs/bosun-v3.1-1.7b-GGUF`. Of the 696 GGUF repos carrying any
  decision-flavoured tag, 506 carry `decision-model`.
- Neighbouring tags are noisy on their own: `typed-decisions`, `systemone`, `decision-index`
  also sit on chat models (`Darwin-27B-RSI`, `Qwen3.8-27B-...-Heretic`, `Ekbasis-Skopos`) and
  on Cloudflare's `clairic`, an extraction model. `decision-making` and `calibration` are
  far too broad (RL agents, quantization calibration).
- The named examples:

  | Model | Source tags | GGUF repo | Caught by |
  |---|---|---|---|
  | Cloudflare Clef-flash 9B | `decision-model` | ggml-org, bartowski, NANI-Nithin (all tagged) | rule 1 |
  | Hanno-Labs Bosun v3.1 1.7B | `decision-model` | `Hanno-Labs/bosun-v3.1-1.7b-GGUF` (tagged) | rule 1 |
  | Torchcast Decision 4B | only `typed-decisions`, `jevbench` | `mradermacher/torchcast-decision-4b-GGUF` | rule 2 |
  | LiTiL Arbit 1.7B | `decision-model` | **none found** (searched `arbit`, `arbit-1.7b` with the gguf filter) | rule 1 (source repo, shows with GGUF-only off) |

- **Runtime support differs, from the cards themselves:** Clef-Flash GGUF runs as a decision
  model in llama.cpp (`/v1/systemone`, PR 29831, merged 2026-10-03, text-only). Bosun's GGUF
  card: "a client must implement Bosun's decision-token readout". Torchcast's card: llama.cpp
  "gives different probabilities" and its GGUF backend "could not run this model".
- Some GGUFs declare it in the file header: `clef.decision.type = clef`,
  `lfm2.decision.type = lfm2-d1`. Bosun (`qwen3`) and Torchcast (`qwen35`) GGUFs don't.
- Capstan's fit math already reads these files correctly (Clef-Flash's own `clef`
  architecture gives a full shape: 32 layers, hybrid linear/full attention, KV heads 4).

## Approaches considered
- **A. `decision-model` tag only.** Simple, verified, zero false positives seen. Misses
  Torchcast Decision (all sizes) and behaviour-tuned Clef derivatives.
- **B. Tag + name rule + repo-page base-model lookup** ✅ recommended. Catches every named
  example that has a GGUF, keeps search free of extra calls, and the name rule needs a
  decision-flavoured tag too, so a chat model called "Decision-something" with no such tag
  stays out.
- **C. Read GGUF headers during search** for `*.decision.*` keys. Exact for files that
  declare it, but costs several MB per repo per search and misses Bosun and Torchcast
  anyway. Rejected for search; used only as an optional note on the repo page (below).

## Detection (one place: `modeltype.classify`, plus `hub.repo_kind`)
1. Tag `decision-model` → Decision. *(verified on the live Hub)*
2. Repo name contains `decision`, `decide` or `decider` **and** the repo has at least one of:
   `typed-decisions`, `typed-decision`, `decision-index`, `structured-decisions`,
   `calibrated-probabilities`, `calibrated-decisions`, `decision-engine`, `decision-api`,
   `jevbench`, `decision`, `system-one`, `systemone` → Decision.
   Today this adds 34 GGUF repos (torchcast-decision 4B/12B/31B, Nexus-SmallDecision,
   ThoxDecide, chinese-decision, LingDT-Decision...). *Checked by name for all 34; model card
   read only for Torchcast. The rest are a guess by name + tag.*
3. Repo page only: if the repo carries one of the rule-2 tags but isn't Decision yet,
   follow `base_model` up to 2 hops; a base with `decision-model` makes it Decision.
   Catches `clef-flash-heretic-GGUF` and `Clef-Flash-ReducedSycophancy-m0.5-GGUF` (both
   2 hops to `Cloudflare/clef-flash`). Didn't trigger on Darwin-27B-RSI, clairic or cerno.
   *That abliterated or steered Clef derivatives still decide correctly is a guess.*
- Known misses, left as today on purpose: `cerno` (apertixai) and other repos with only
  generic decision tags and no decision name. No safe rule separates them from the chat
  models above.

## How it sits with the existing types
- **Decision replaces Text** and the other output badges (Speech-to-text, Embeddings, Omni):
  those describe what a model produces, and a decision model produces probabilities.
- **Vision stays** when the model takes images, with the same projector rule as today
  ("Vision · mmproj" / "Vision · no mmproj"), because image input still needs the mmproj.
- **Filters:** the Decision chip shows them. They leave the Text chip (not chat models).
  A Decision model with a Vision badge also shows under Vision, as every badge does today.
- **Hub-side half of the search:** there is no pipeline tag to query, so the Decision filter
  queries the Hub by tag (`filter=["gguf", "decision-model"]`) alongside the 200-repo pool
  classified locally (that pool is where rule 2 finds Torchcast). Same merge as today.
- **Fit:** the context slider and KV cache stay on for Decision models (they read a prompt).
- **CLI:** `--type decision` comes from the same bucket list; JSON rows carry `"decision"`.

## UI
- Badge: `[Decision]` with Phosphor duotone `ph-signpost`, tooltip "Returns a probability for
  each option you give it, instead of chatting". Example row:
  `[Decision] [Vision · mmproj] [9B]  53K ♡… 2mo`
- Filter row: All · Text · Vision · Audio · Image · Video · Embeddings · **Decision**.
- Results meta: "N decision models".

## Optional (say yes or no): runtime note on the repo page
After the fit check reads a file's header, a Decision repo gets one line under the fit light:
- header has a `*.decision.*` key → "Declares a decision head (`clef`)".
- header has none → "No decision head in this file: check the model card for how to run it".
No claim about which runtime supports which head; only what the file says. This answers
"will it fit" *and* "is this GGUF the decision model or just its weights", which the cards
show is a real trap (Bosun, Torchcast).

## Smaller decisions (my calls)
- No version bump and no release; CHANGELOG gets an "Unreleased" entry.
- Matching is case-insensitive, like the existing tags.
- `settings.json` accepts `type_filter: "decision"`.

## Tests
- Real repo metadata as fixtures (tags copied from the Hub on 2026-12-18): Clef-Flash
  (ggml-org, bartowski), Bosun v3.1 GGUF, torchcast-decision-4b GGUF, d1-Omni-2B GGUF;
  and the false-positive set that must stay non-Decision: Darwin-27B-RSI GGUF,
  Qwen3.8-27B-Perplexing-Pegasus-Heretic GGUF, clairic GGUF, Ekbasis-Skopos GGUF,
  Arete-27B-Uncensored GGUF (tag `decision`, no decision name).
- Base-model hop with a fake `model_info`; existing modeltype tests unchanged and green.
