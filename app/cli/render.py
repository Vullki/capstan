"""Output for the CLI: readable text for people, one JSON document (or NDJSON lines) for agents."""
from __future__ import annotations

import json
import sys

GB, MB = 1024 ** 3, 1024 ** 2


def setup_stdio() -> None:
    """UTF-8 out, whatever the console code page or pipe: model names can be Arabic, Russian, emoji."""
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def gb(n) -> str:
    if n is None:
        return "?"
    return f"{n / GB:.1f} GB" if n >= GB else f"{round(n / MB)} MB"


def table(rows: list[list], headers: list[str] | None = None) -> str:
    rows = [[("" if c is None else str(c)) for c in r] for r in rows]
    if headers:
        rows = [headers] + rows
    if not rows:
        return ""
    widths = [max(len(r[i]) for r in rows if i < len(r)) for i in range(max(len(r) for r in rows))]
    lines = ["  ".join(c.ljust(widths[i]) for i, c in enumerate(r)).rstrip() for r in rows]
    return "\n".join(lines)


def is_tty() -> bool:
    try:
        return sys.stdout.isatty()
    except (AttributeError, ValueError):
        return False


class Out:
    def __init__(self, json_mode: bool):
        self.json = json_mode
        self.streamed = False     # NDJSON lines went out: anything after them must be one line too

    def data(self, obj, human=None) -> None:
        """The command's result: JSON for agents, human(obj) text for people."""
        if self.json:
            print(json.dumps(obj, ensure_ascii=False, indent=2, default=str))
        else:
            text = human(obj) if human else json.dumps(obj, ensure_ascii=False, indent=2, default=str)
            if text:
                print(text)
        sys.stdout.flush()

    def error(self, slug: str, message: str, extra: dict | None = None) -> None:
        if self.json:
            print(json.dumps({"error": {"code": slug, "message": message, **(extra or {})}},
                             ensure_ascii=False, indent=None if self.streamed else 2, default=str))
            sys.stdout.flush()
            return
        print(f"capstan: {message}", file=sys.stderr)
        choices = (extra or {}).get("choices")
        if choices:
            print("  choices: " + ", ".join(map(str, choices)), file=sys.stderr)

    def note(self, text: str) -> None:
        """Side remarks: never on stdout in JSON mode, so the document stays clean."""
        print(text, file=sys.stderr if self.json else sys.stdout)

    def event(self, obj: dict) -> None:
        """One NDJSON line (JSON mode only; human progress is drawn by the caller)."""
        self.streamed = True
        print(json.dumps(obj, ensure_ascii=False, default=str))
        sys.stdout.flush()
