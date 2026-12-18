"""Hugging Face Hub: search, link parsing, file listing, quant grouping."""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

from huggingface_hub import HfApi
from huggingface_hub.utils import GatedRepoError, RepositoryNotFoundError

from core import modeltype

api = HfApi()

SORTS = {"downloads": "downloads", "trending": "trending_score", "likes": "likes", "updated": "last_modified"}

_QUANT = re.compile(
    r"(?<![A-Za-z0-9])("
    r"IQ[1-4]_(?:XXS|XS|S|M|NL|L)|IQ4_NL|IQ4_XS|"
    r"Q[2-8]_K(?:_[XSML]{1,2})?|Q[4-8]_[01]|Q2_K_L|Q3_K_XL|Q4_K_XL|Q5_K_XL|Q6_K_XL|Q8_K_XL|"
    r"TQ[12]_0|MXFP4(?:_MOE)?|NVFP4|F16|F32|BF16|FP16|FP8"
    r")(?![A-Za-z0-9])", re.IGNORECASE)
_SPLIT = re.compile(r"-(\d{5})-of-(\d{5})\.gguf$", re.IGNORECASE)
_PARAMS = re.compile(r"(?<![A-Za-z0-9.])(E?\d+(?:\.\d+)?)\s?([BM])(?![A-Za-z])", re.IGNORECASE)
_REPO_ID = re.compile(r"^[A-Za-z0-9][\w.\-]*/[\w.\-]+$")

# Rough bits per weight, used to sort quants from small to large.
_QUANT_ORDER = ["IQ1", "TQ1", "IQ2", "TQ2", "Q2", "IQ3", "Q3", "IQ4", "MXFP4", "NVFP4", "Q4",
                "Q5", "Q6", "Q8", "FP8", "F16", "FP16", "BF16", "F32"]


def size_class(text: str) -> str | None:
    m = None
    for m in _PARAMS.finditer(text.replace("_", " ")):
        pass  # take the last match, e.g. "Qwen3.5-9B" -> 9B, not the 3.5
    if not m:
        return None
    n, unit = m.group(1).upper(), m.group(2).upper()
    return f"{n}{unit}"


POOL = 200      # general results classified locally when a type filter is on
MAX_FILTERED = 60


def _row(m) -> dict:
    author, _, name = m.id.partition("/")
    files = [s.rfilename for s in m.siblings] if m.siblings is not None else None
    kind = modeltype.classify(m.pipeline_tag, m.tags, files, m.id)
    return {
        "id": m.id, "author": author, "name": name,
        "downloads": m.downloads or 0, "likes": m.likes or 0,
        "updated": m.last_modified.isoformat() if m.last_modified else None,
        "trending": getattr(m, "trending_score", None) or 0,
        "gated": bool(m.gated), "pipeline": m.pipeline_tag,
        "size_class": size_class(name),
        "gguf": "gguf" in (m.tags or []),
        "types": kind["types"], "buckets": kind["buckets"], "vision_projector": kind["vision_projector"],
    }


def _query(query: str, sort: str, gguf_only: bool, limit: int, pipeline_tag: str | None = None,
           tag: str | None = None) -> list[dict]:
    kwargs = dict(search=query or None, sort=SORTS.get(sort, "downloads"), limit=limit,
                  expand=["downloads", "likes", "lastModified", "trendingScore", "gated",
                          "pipeline_tag", "tags", "siblings"])
    if gguf_only:
        kwargs["filter"] = ["gguf", tag] if tag else "gguf"
    elif tag:
        kwargs["filter"] = tag
    if pipeline_tag:
        kwargs["pipeline_tag"] = pipeline_tag
    return [_row(m) for m in api.list_models(**kwargs)]


_SORT_KEY = {"downloads": "downloads", "likes": "likes", "trending": "trending", "updated": "updated"}


def merge_results(lists: list[list[dict]], sort: str) -> list[dict]:
    """Several result lists -> one, each repo once, ranked by the chosen sort (highest first)."""
    seen: dict[str, dict] = {}
    for rows in lists:
        for r in rows:
            seen.setdefault(r["id"], r)
    key = _SORT_KEY.get(sort, "downloads")
    return sorted(seen.values(), key=lambda r: (r.get(key) is not None, r.get(key) or 0), reverse=True)


def search(query: str, sort: str = "downloads", gguf_only: bool = True,
           type_filter: str = "all", limit: int = 40) -> list[dict]:
    pipelines = modeltype.BUCKET_PIPELINES.get(type_filter) or []
    tags = modeltype.BUCKET_TAGS.get(type_filter) or []
    if not (pipelines or tags):
        return _query(query, sort, gguf_only, limit)
    # Hub-side: repos labeled with this type (by pipeline tag, or by a community tag for types
    # the Hub has no pipeline for). Local: a wider pool, classified by our rules, so repos
    # Hugging Face left unlabeled still show up.
    jobs = ([dict(limit=POOL)] + [dict(limit=limit, pipeline_tag=p) for p in pipelines]
            + [dict(limit=limit, tag=t) for t in tags])
    lists, errors = [], []
    with ThreadPoolExecutor(max_workers=len(jobs)) as ex:
        for fut in [ex.submit(_query, query, sort, gguf_only, **j) for j in jobs]:
            try:
                lists.append(fut.result())
            except Exception as e:   # one failed query shouldn't sink the whole search
                errors.append(e)
    if not lists:
        raise errors[0]
    return [r for r in merge_results(lists, sort) if type_filter in r["buckets"]][:MAX_FILTERED]


def parse_link(text: str) -> dict | None:
    """Repo ID or Hugging Face URL -> {repo_id, file?, revision?}. None if it isn't one."""
    t = text.strip().strip('"').strip("'")
    if not t:
        return None
    if _REPO_ID.match(t) and "://" not in t:
        return {"repo_id": t}
    if "://" not in t and t.split("/")[0] in ("huggingface.co", "hf.co", "www.huggingface.co"):
        t = "https://" + t
    u = urlparse(t)
    if u.netloc.lower() not in ("huggingface.co", "www.huggingface.co", "hf.co"):
        return None
    parts = [p for p in u.path.split("/") if p]
    if parts and parts[0] in ("models",):
        parts = parts[1:]
    if parts and parts[0] in ("datasets", "spaces"):
        return {"error": "That link is a dataset or Space. Capstan downloads models."}
    if len(parts) < 2:
        return None
    out = {"repo_id": f"{parts[0]}/{parts[1]}"}
    if len(parts) >= 4 and parts[2] in ("blob", "resolve", "tree"):
        out["revision"] = parts[3]
        if len(parts) > 4 and parts[2] != "tree":
            out["file"] = "/".join(parts[4:])
    return out


def quant_of(filename: str) -> str | None:
    base = filename.rsplit("/", 1)[-1]
    found = _QUANT.findall(base)
    return found[-1].upper() if found else None


def _quant_rank(q: str | None) -> int:
    if not q:
        return 999
    for i, p in enumerate(_QUANT_ORDER):
        if q.startswith(p):
            return i
    return 500


def _common_prefix(names: list[str]) -> str:
    if len(names) < 2:
        return ""
    a, b = min(names), max(names)
    i = 0
    while i < len(a) and i < len(b) and a[i] == b[i]:
        i += 1
    cut = max(a.rfind("-", 0, i + 1), a.rfind("_", 0, i + 1), a.rfind(".", 0, i + 1))
    return a[:cut + 1] if cut > 0 else ""


def _base_models(info) -> list[str]:
    cd = getattr(info, "card_data", None)
    base = getattr(cd, "base_model", None) if cd else None
    if isinstance(base, str):
        return [base]
    return [b for b in (base or []) if isinstance(b, str)]


DECISION_HOPS = 2


def _decision_base(info, first_base=None) -> bool:
    """Does a base model up to DECISION_HOPS back carry the decision-model tag?
    (GGUF ports of retuned decision models often lose the tag on the way.)
    first_base: the first base model's info, when the caller already fetched it."""
    cur = info
    for hop in range(DECISION_HOPS):
        bases = _base_models(cur)
        if not bases:
            return False
        if hop == 0 and first_base is not None:
            cur = first_base
        else:
            try:
                cur = api.model_info(bases[0], expand=["tags", "cardData"])
            except Exception:
                return False   # base model gone, gated or offline: no evidence
        if modeltype.DECISION_TAG in {(t or "").lower() for t in getattr(cur, "tags", None) or []}:
            return True
    return False


def repo_kind(info, files: list[str]) -> dict:
    """Classify a repo; if it carries no type at all, borrow its base model's labels.
    A repo with decision-flavoured tags that isn't Decision yet asks its base models."""
    # The evidence the kind came from: the repo's own, or its base model's when it has none.
    pipeline, tags = getattr(info, "pipeline_tag", None), list(getattr(info, "tags", None) or [])
    name = getattr(info, "id", None)
    kind = modeltype.classify(pipeline, tags, files, name)
    own_tags, first_base = tags, None
    if kind["types"] == ["unlabeled"]:
        bases = _base_models(info)
        if bases:
            try:
                first_base = api.model_info(bases[0], expand=["pipeline_tag", "tags", "cardData"])
                # The base's tags go with the base's own name, never with this repo's.
                pipeline, tags = first_base.pipeline_tag, list(first_base.tags or [])
                name = getattr(first_base, "id", None) or bases[0]
                kind = modeltype.classify(pipeline, tags, files, name)
            except Exception:
                pass   # base model gone, gated or offline: stay Unlabeled
    hinted = {t.lower() for t in own_tags + tags if t} & modeltype.DECISION_HINTS
    if "decision" not in kind["types"] and hinted and _decision_base(info, first_base):
        kind = modeltype.classify(pipeline, tags + [modeltype.DECISION_TAG], files, name)
    return kind


def _is_imatrix(name: str) -> bool:
    """Importance-matrix calibration data (unsloth ships imatrix_unsloth.gguf). Not a model."""
    return "imatrix" in name.rsplit("/", 1)[-1].lower()


def group_gguf(files: list[dict]) -> tuple[list[dict], list[dict]]:
    """Repo files -> (GGUF model rows, other files). Split parts become one model; mmproj
    files are separate rows; imatrix files are calibration data, so they go with the others."""
    groups: dict[str, dict] = {}
    others = []
    for f in files:
        p = f["path"]
        if not p.lower().endswith(".gguf") or _is_imatrix(p):
            others.append(f)
            continue
        m = _SPLIT.search(p)
        key = _SPLIT.sub(".gguf", p) if m else p
        g = groups.setdefault(key, {"key": key, "files": [], "size": 0, "parts": 0})
        g["files"].append({"path": p, "size": f["size"], "sha256": f["sha256"]})
        g["size"] += f["size"]
        g["parts"] += 1
    gguf = []
    names = [k.rsplit("/", 1)[-1] for k in groups if "mmproj" not in k.lower()]
    prefix = _common_prefix(names)
    for key, g in groups.items():
        base = key.rsplit("/", 1)[-1]
        is_mmproj = "mmproj" in base.lower()
        g["files"].sort(key=lambda x: x["path"])
        q = quant_of(base)
        label = base[len(prefix):] if prefix and base.startswith(prefix) else base
        label = label.removesuffix(".gguf")
        gguf.append({**g, "name": base, "label": label or base, "quant": q,
                     "folder": key.rsplit("/", 1)[0] if "/" in key else "",
                     "mmproj": is_mmproj, "header_file": g["files"][0]["path"]})
    gguf.sort(key=lambda x: (x["mmproj"], _quant_rank(x["quant"]), x["size"]))
    return gguf, sorted(others, key=lambda f: f["path"])


def repo(repo_id: str, revision: str | None = None) -> dict:
    """Repo summary plus its files, with GGUFs grouped into downloadable models."""
    try:
        info = api.model_info(repo_id, revision=revision, expand=["downloads", "likes", "lastModified", "gated", "gguf", "cardData", "tags", "pipeline_tag"])
    except RepositoryNotFoundError:
        return {"error": "Repo not found. It may be private, or the name is wrong."}
    except GatedRepoError:
        info = None

    files, folders = [], set()
    try:
        for f in api.list_repo_tree(repo_id, recursive=True, revision=revision):
            if hasattr(f, "size"):
                lfs = getattr(f, "lfs", None)
                sha = getattr(lfs, "sha256", None) if lfs else None
                files.append({"path": f.path, "size": f.size or 0, "sha256": sha})
    except GatedRepoError:
        return {"error": "gated", "repo_id": repo_id,
                "message": "This repo is gated. Request access on its page, then log in under Settings → Hugging Face account."}

    gguf, others = group_gguf(files)

    gi = getattr(info, "gguf", None) or {}
    kind = repo_kind(info, [f["path"] for f in files])
    return {
        "types": kind["types"],
        "vision_projector": kind["vision_projector"],
        "repo_id": repo_id,
        "revision": revision,
        "author": repo_id.split("/")[0],
        "name": repo_id.split("/")[1],
        "downloads": getattr(info, "downloads", 0) or 0,
        "likes": getattr(info, "likes", 0) or 0,
        "updated": info.last_modified.isoformat() if info and info.last_modified else None,
        "gated": bool(getattr(info, "gated", False)),
        "params": gi.get("total"),
        "architecture": gi.get("architecture"),
        "context_max": gi.get("context_length"),
        "size_class": size_class(repo_id.split("/")[1]),
        "gguf": gguf,
        "other": sorted(others, key=lambda f: f["path"]),
        "total_size": sum(f["size"] for f in files),
    }
