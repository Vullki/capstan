"""Model check shared by the window and the CLI: GGUF shape, fit per quant, which files to fetch."""
from __future__ import annotations

import re

from core import fit, gguf, hub, machine, store

# Types that read a prompt into a KV cache (decision models too: one pass over the prompt).
CHAT_TYPES = {"text", "vision", "vision_no_proj", "omni", "stt", "decision"}


def is_chat(types: list[str] | None) -> bool:
    """Same rule as isChatModel in ui/app.js: unknown or unlabeled counts as chat (has a KV cache)."""
    return not types or "unlabeled" in types or any(t in CHAT_TYPES for t in types)


def decision_note(types: list[str] | None, shape: dict | None) -> str | None:
    """For a decision model whose header was read: what the file says about a decision head.
    Same wording as the window's fit note. None when it isn't a decision model or we don't know."""
    if "decision" not in (types or []) or not shape or "decision_head" not in shape:
        return None
    head = shape["decision_head"]
    if not head:
        return "No decision head in this file: check the model card for how to run it"
    return "Declares a decision head" + ("" if head == "yes" else f" ({head})")


def folder_name(repo_id: str) -> str:
    """Default download folder for a repo: its name without a trailing -GGUF."""
    name = repo_id.split("/", 1)[-1]
    name = re.sub(r"[-_.]?gguf$", "", name, flags=re.IGNORECASE)
    return re.sub(r'[<>:"/\\|?*]', "_", name) or "model"


def shape_for(repo_id: str, header_file: str, revision: str | None = None) -> dict | None:
    """The model's shape from its GGUF header (cached). None when the header isn't a model's."""
    key = f"{repo_id}@{revision or 'main'}:{header_file}"
    old = store.cached_shape(key)
    if old and old.get("layers") and "decision_head" in old:
        return old
    try:
        s = gguf.model_shape(gguf.read_metadata(repo_id, header_file, revision))
    except Exception:
        # Shapes cached by 1.6 and earlier lack decision_head and are read again; offline, the old
        # one is still right for the fit (and a missing decision_head reads as "unknown").
        if old and old.get("layers"):
            return old
        raise
    if not s.get("layers"):
        # No layers means this isn't a model header (calibration data, a tokenizer...).
        # An empty shape would zero the KV cache and make every quant look like it fits.
        return None
    store.cache_shape(key, s)
    return s


def fit_items(items: list[dict], shape: dict | None, ctx: int, judge: str = "free",
              kv_type: str = "f16", text: bool = True) -> dict:
    """items: [{key, size}] -> {vram, ram, gpu, est: {key: estimate}}, judged against the live machine."""
    m = machine.snapshot()
    g = m["gpu"]
    vram = (g["free"] if judge == "free" else g["total"]) if g else 0
    ram = m["ram"]["available"] if judge == "free" else m["ram"]["total"]
    kvb = store.KV_BYTES.get(kv_type, 2.0)
    return {"vram": vram, "ram": ram, "gpu": bool(g),
            "est": {it["key"]: fit.estimate(int(it["size"]), shape, int(ctx), vram, ram, kvb, text=bool(text))
                    for it in items}}


def _err(code: str, message: str, **extra) -> dict:
    return {"error": {"code": code, "message": message, **extra}}


def load_repo(target: str) -> dict:
    """Repo id or Hugging Face link -> hub.repo(), with errors as {"error": {"code", "message"}}."""
    link = hub.parse_link(target or "")
    if not link:
        return _err("bad_target", f"Not a Hugging Face repo or link: {target!r}. Use owner/name or a huggingface.co URL.")
    if link.get("error"):
        return _err("bad_target", link["error"])
    r = hub.repo(link["repo_id"], link.get("revision"))
    if r.get("error") == "gated":
        return _err("gated", r.get("message") or "This repo is gated.")
    if r.get("error"):
        return _err("not_found", r["error"])
    if link.get("file"):
        r["link_file"] = link["file"]
    return r


def check_repo(target: str, ctx: int | None = None, judge: str | None = None,
               kv_type: str | None = None, quant: str | None = None) -> dict:
    """Every GGUF in a repo with its size and fit on this machine (or one quant with quant=)."""
    s = store.settings()
    ctx = int(ctx or s["context"])
    judge = judge or s["judge"]
    kv_type = kv_type or s["kv_type"]
    r = load_repo(target)
    if r.get("error"):
        return r
    rows = r["gguf"]
    if quant:
        picked = pick_files(r, quant, mmproj="none")
        if picked.get("error"):
            return picked
        rows = [g for g in rows if g["files"] and g["files"][0]["path"] == picked["files"][0]["path"]]
    models = [g for g in rows if not g["mmproj"]]
    chat = is_chat(r.get("types"))
    shape = None
    first = next((g for g in r["gguf"] if not g["mmproj"]), None)
    if first and chat:
        try:
            shape = shape_for(r["repo_id"], first["header_file"], r.get("revision"))
        except Exception:
            shape = None   # header unreadable: fit falls back to a size-based estimate (approx)
    f = fit_items([{"key": g["key"], "size": g["size"]} for g in models], shape, ctx, judge, kv_type, chat)
    repo_info = {k: v for k, v in r.items() if k not in ("gguf", "other")}
    return {"repo": repo_info, "ctx": ctx, "judge": judge, "kv_type": kv_type,
            "vram": f["vram"], "ram": f["ram"], "gpu": f["gpu"], "shape": shape, "chat": chat,
            "quants": [{"key": g["key"], "quant": g["quant"], "label": g["label"], "size": g["size"],
                        "parts": g["parts"], "mmproj": g["mmproj"],
                        "fit": None if g["mmproj"] else f["est"].get(g["key"])} for g in rows]}


def _projector(rows: list[dict], mmproj: str | None) -> dict | None:
    projs = [g for g in rows if g["mmproj"]]
    if not projs:
        return None
    if mmproj and mmproj not in ("auto", "none"):
        want = mmproj.lower()
        return next((g for g in projs if g["key"].lower() == want or g["name"].lower() == want), None)
    f16 = [g for g in projs if re.search(r"(?<!b)f16", g["name"].lower())]
    return (f16 or sorted(projs, key=lambda g: g["size"]))[0]


def pick_files(repo: dict, wanted: str, mmproj: str | None = "auto") -> dict:
    """Which files a download of `wanted` (a quant, or a file path in the repo) fetches."""
    rows = repo.get("gguf", [])
    w = (wanted or "").strip()
    # A file path: exactly that file, nothing added.
    every = [f for g in rows for f in g["files"]] + list(repo.get("other", []))
    byfile = next((f for f in every if f["path"].lower() == w.lower()
                   or f["path"].rsplit("/", 1)[-1].lower() == w.lower()), None)
    models = [g for g in rows if not g["mmproj"]]
    if byfile and not any(g["key"].lower() == w.lower() and g["parts"] > 1 for g in rows):
        group = next((g for g in rows if byfile in g["files"]), None)
        files = group["files"] if group and group["parts"] > 1 else [byfile]
        return {"files": files, "quant": group["quant"] if group else hub.quant_of(byfile["path"]),
                "size": sum(f["size"] for f in files), "mmproj_file": None}
    choices = [g["quant"] for g in models if g["quant"]]
    exact = [g for g in models if g["quant"] and g["quant"].lower() == w.lower()]
    if not exact:
        exact = [g for g in models if g["quant"] and g["quant"].lower().startswith(w.lower())]
    if not exact:
        return _err("not_found", f"No {w} in {repo.get('repo_id')}.", choices=choices)
    if len({g["quant"] for g in exact}) > 1:
        return _err("ambiguous", f"{w} matches more than one quant.", choices=[g["quant"] for g in exact])
    if len(exact) > 1:   # same quant in several folders/variants: name the files
        return _err("ambiguous", f"{w} exists as more than one file; name the file.",
                    choices=[g["key"] for g in exact])
    g = exact[0]
    files = list(g["files"])
    proj = None
    if repo.get("vision_projector") and mmproj != "none":
        proj = _projector(rows, mmproj)
        if mmproj not in (None, "auto") and proj is None:
            return _err("not_found", f"No projector {mmproj} in {repo.get('repo_id')}.",
                        choices=[p["key"] for p in rows if p["mmproj"]])
        if proj:
            files += proj["files"]
    return {"files": files, "quant": g["quant"], "size": sum(f["size"] for f in files),
            "mmproj_file": proj["files"][0]["path"] if proj else None}
