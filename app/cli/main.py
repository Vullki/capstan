"""Parser, command registry, dispatch and exit codes for `capstan`."""
from __future__ import annotations

import argparse
import os
import sys
import traceback

from cli import render

OK, FAILED, USAGE, NOT_FOUND, WONT_FIT, HF_REFUSED, PAUSED, INTERRUPTED = 0, 1, 2, 3, 4, 5, 6, 130
EXIT_CODES = {OK: "ok", FAILED: "failed", USAGE: "bad usage", NOT_FOUND: "not found (repo, file, job)",
              WONT_FIT: "won't fit / not enough disk", HF_REFUSED: "Hugging Face refused (gated, bad token, offline)",
              PAUSED: "paused, not finished", INTERRUPTED: "interrupted"}


class CliError(Exception):
    def __init__(self, code: int, slug: str, message: str, **extra):
        super().__init__(message)
        self.code, self.slug, self.message, self.extra = code, slug, message, extra


class _Exit(Exception):
    def __init__(self, code: int):
        self.code = code


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise CliError(USAGE, "usage", f"{message}. See: capstan help {self.prog.split()[-1]}"
                       if self.prog != "capstan" else f"{message}. See: capstan help")

    def exit(self, status=0, message=None):
        if message:
            print(message, file=sys.stderr)
        raise _Exit(status)


COMMANDS: dict[str, dict] = {}
GROUPS = [("Inspect", ["status", "machine", "queue", "library", "settings", "version", "doctor"]),
          ("Models", ["search", "check"]),
          ("Act", ["download", "pause", "resume", "cancel", "clear", "rm", "login", "logout", "whoami", "open"]),
          ("Update", ["upgrade"]),
          ("Help", ["help", "commands"])]


def arg(*flags, **kw):
    return flags, kw


def command(name: str, help: str, *args, description: str | None = None):
    """Register `capstan <name>`. fn(ns, out) -> exit code (None means 0)."""
    def deco(fn):
        COMMANDS[name] = {"fn": fn, "help": help, "description": description or help, "args": args}
        return fn
    return deco


def build_parser() -> tuple[_Parser, dict]:
    common = _Parser(add_help=False)
    common.add_argument("--json", action="store_true", help="Print one JSON document (NDJSON for progress) for scripts and AI agents")
    root = _Parser(prog="capstan", add_help=False, parents=[common])
    sub = root.add_subparsers(dest="cmd", parser_class=_Parser, metavar="command")
    subs = {}
    for name, c in COMMANDS.items():
        sp = sub.add_parser(name, help=c["help"], description=c["description"], parents=[common],
                            formatter_class=argparse.RawDescriptionHelpFormatter)
        for flags, kw in c["args"]:
            sp.add_argument(*flags, **kw)
        subs[name] = sp
    return root, subs


def describe(subs: dict) -> list[dict]:
    """Every command and its options as data (`capstan commands --json`)."""
    out = []
    for name, sp in subs.items():
        args = []
        for a in sp._actions:
            if isinstance(a, argparse._HelpAction):
                continue
            args.append({"name": a.option_strings[-1] if a.option_strings else a.dest,
                         "positional": not a.option_strings, "help": a.help,
                         "required": bool(a.required) if a.option_strings else a.nargs not in ("?", "*"),
                         "choices": list(a.choices) if a.choices else None,
                         "default": a.default if a.default not in (None, False, argparse.SUPPRESS) else None,
                         "flag": isinstance(a, (argparse._StoreTrueAction, argparse._StoreFalseAction))})
        out.append({"name": name, "help": COMMANDS[name]["help"], "args": args})
    return out


def _load_commands():
    from cli import inspect  # noqa: F401  (registers its commands)
    for mod in ("models", "queue", "upgrade"):
        try:
            __import__(f"cli.{mod}")
        except ModuleNotFoundError as e:
            if e.name != f"cli.{mod}":
                raise


def run(argv: list[str]) -> int:
    render.setup_stdio()
    out = render.Out("--json" in argv)
    try:
        _load_commands()
        root, subs = build_parser()
        if "-h" in argv or "--help" in argv:          # `capstan x --help` == `capstan help x`
            rest = [a for a in argv if a not in ("-h", "--help", "--json")]
            argv = ["help", *rest[:1]] + (["--json"] if out.json else [])
        ns = root.parse_args(argv)
        if not ns.cmd:
            from cli import inspect
            return inspect.summary(out) or OK
        ns._subs, ns._root = subs, root
        return COMMANDS[ns.cmd]["fn"](ns, out) or OK
    except _Exit as e:
        return e.code
    except CliError as e:
        out.error(e.slug, e.message, e.extra)
        return e.code
    except KeyboardInterrupt:
        out.error("interrupted", "Interrupted.")
        return INTERRUPTED
    except Exception as e:   # never a traceback on an agent's screen; CAPSTAN_DEBUG=1 shows it
        if os.environ.get("CAPSTAN_DEBUG"):
            traceback.print_exc()
        out.error("internal", f"{type(e).__name__}: {e}"[:400])
        return FAILED
