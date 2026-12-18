"""Model commands: search the Hub, check every quant's fit on this PC."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from cli import render
from cli.main import HF_REFUSED, NOT_FOUND, USAGE, WONT_FIT, CliError, arg, command
from core import check, hub, modeltype, store

gb = render.gb
FITS_CAP = 10          # --fits reads one GGUF header per result: only the top ones
LEVEL = {"fits": "Fits", "partial": "Partial", "none": "Won't run"}
_NETWORK_MODULES = ("requests", "httpx", "urllib3", "huggingface_hub", "socket", "ssl", "http")


def hub_error(e: Exception) -> CliError | None:
    """A network / Hugging Face failure -> exit 5 with one line. None if it's something else (a bug)."""
    mods = {c.__module__.split(".")[0] for c in type(e).__mro__}
    if isinstance(e, (OSError, TimeoutError)) or mods & set(_NETWORK_MODULES):
        return CliError(HF_REFUSED, "hf_unreachable", f"Couldn't reach Hugging Face: {type(e).__name__}: {e}"[:300])
    return None


def call_hub(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except Exception as e:
        err = hub_error(e)
        if err:
            raise err
        raise


_CODES = {"not_found": NOT_FOUND, "gated": HF_REFUSED, "bad_target": USAGE, "ambiguous": USAGE,
          "hf_unreachable": HF_REFUSED}


def raise_for(result: dict) -> None:
    """Turn a core {"error": {...}} into the CLI's exit code."""
    e = result.get("error") if isinstance(result, dict) else None
    if e:
        extra = {k: v for k, v in e.items() if k not in ("code", "message")}
        raise CliError(_CODES.get(e["code"], NOT_FOUND), e["code"], e["message"], **extra)


def best_fit(checked: dict) -> dict | None:
    """The biggest quant that fits fully on the GPU, else the biggest partial; None if nothing runs."""
    qs = [q for q in checked.get("quants", []) if not q["mmproj"] and q.get("fit")]
    for level in ("fits", "partial"):
        hits = [q for q in qs if q["fit"]["level"] == level]
        if hits:
            q = max(hits, key=lambda q: q["size"])
            return {"quant": q["quant"] or q["label"], "size": q["size"], "level": level}
    return None


@command("search", "Search Hugging Face live, with type badges; --fits adds the best quant for this PC",
         arg("words", nargs="+", help="What to search for"),
         arg("--type", choices=["all", *modeltype.BUCKETS], default=None, help="Only this kind of model"),
         arg("--sort", choices=list(hub.SORTS), default=None, help="Order (default from settings)"),
         arg("--all-files", action="store_true", help="Include repos without GGUF files"),
         arg("--fits", action="store_true", help=f"Also find the best quant that fits (top {FITS_CAP} results)"),
         arg("--limit", type=int, default=20, help="How many results (default 20)"))
def search(ns, out):
    s = store.settings()
    rows = call_hub(hub.search, " ".join(ns.words), sort=ns.sort or s["sort"], gguf_only=not ns.all_files,
                    type_filter=ns.type or "all")[:max(1, ns.limit)]
    if ns.fits:
        def fit_one(r):
            try:
                c = check.check_repo(r["id"])
            except Exception:
                return None
            return None if c.get("error") else best_fit(c)
        targets = [r for r in rows[:FITS_CAP] if r.get("gguf")]
        with ThreadPoolExecutor(max_workers=5) as ex:
            for r, bf in zip(targets, ex.map(fit_one, targets)):
                r["best_fit"] = bf

    def human(d):
        if not d["results"]:
            return "No models found."
        head = ["MODEL", "TYPE", "DOWNLOADS", "LIKES"] + (["BEST FIT"] if ns.fits else [])
        body = []
        for r in d["results"]:
            line = [r["id"], ", ".join(r.get("types") or []), r["downloads"], r["likes"]]
            if ns.fits:
                bf = r.get("best_fit")
                line.append(f"{bf['quant']} {gb(bf['size'])} {LEVEL[bf['level']]}" if bf else
                            ("-" if "best_fit" not in r else "nothing runs"))
            body.append(line)
        return render.table(body, head)
    out.data({"query": " ".join(ns.words), "results": rows}, human)


def _detail(f: dict) -> str:
    parts = f"weights {gb(f['weights'])} · KV {gb(f['kv'])} · overhead {gb(f['overhead'])}"
    if f["level"] == "partial" and f.get("gpu_layers") is not None and f.get("layers"):
        parts += f" · {f['gpu_layers']}/{f['layers']} layers on GPU"
    return parts + (" (approx.)" if f.get("approx") else "")


@command("check", "Every quant in a repo with its size and fit on this PC (Fits / Partial / Won't run)",
         arg("repo", help="owner/name or a huggingface.co link"),
         arg("--quant", help="Only this quant (exit 4 if it won't run)"),
         arg("--ctx", type=int, help="Context length (default from settings)"),
         arg("--judge", choices=["free", "total"], help="Judge against free memory now, or the total"),
         arg("--kv", choices=list(store.KV_BYTES), help="KV cache type"))
def check_cmd(ns, out):
    r = call_hub(check.check_repo, ns.repo, ctx=ns.ctx, judge=ns.judge, kv_type=ns.kv, quant=ns.quant)
    raise_for(r)

    def human(d):
        repo = d["repo"]
        head = (f"{repo['repo_id']} · context {d['ctx']} · KV {d['kv_type']} · judged against "
                f"{'free memory now' if d['judge'] == 'free' else 'total memory'} "
                f"({gb(d['vram'])} VRAM, {gb(d['ram'])} RAM)")
        rows = []
        for q in d["quants"]:
            if q["mmproj"]:
                rows.append([q["label"], gb(q["size"]), "Add-on", "vision projector, loaded with the model"])
            else:
                rows.append([q["quant"] or q["label"], gb(q["size"]), LEVEL[q["fit"]["level"]], _detail(q["fit"])])
        note = check.decision_note(repo.get("types"), d.get("shape"))
        if note:
            head += f"\nDecision model · {note}"
        if not rows:
            return head + "\nNo GGUF files in this repo."
        return head + "\n\n" + render.table(rows, ["QUANT", "SIZE", "FIT", "DETAIL"])
    out.data(r, human)
    if ns.quant:
        q = next((q for q in r["quants"] if not q["mmproj"]), None)
        if q and q["fit"]["level"] == "none":
            return WONT_FIT
