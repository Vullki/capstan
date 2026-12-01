"""Shared helpers for the CLI tests: run `capstan ...` in-process with a temp data folder."""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import uuid
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

from core import store  # noqa: E402
from cli import main as cli_main  # noqa: E402


class CliTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._p = [mock.patch.object(store, "DATA_DIR", self.tmp),
                   mock.patch.dict(os.environ, {"CAPSTAN_PIPE": r"\\.\pipe\capstan-test-" + uuid.uuid4().hex[:12]})]
        for p in self._p:
            p.start()
        store.update_settings({"download_root": os.path.join(self.tmp, "Models")})

    def tearDown(self):
        for p in self._p:
            p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_cli(self, *argv, stdin: str | None = None, tty: bool = False):
        """-> (exit code, stdout, stderr)"""
        out, err = io.StringIO(), io.StringIO()
        inp = io.StringIO(stdin or "")
        inp.isatty = lambda: tty
        with mock.patch.object(sys, "stdout", out), mock.patch.object(sys, "stderr", err), \
             mock.patch.object(sys, "stdin", inp):
            code = cli_main.run(list(argv))
        return code, out.getvalue(), err.getvalue()

    def run_json(self, *argv, **kw):
        code, out, err = self.run_cli(*argv, "--json", **kw)
        try:
            data = json.loads(out)
        except ValueError:
            self.fail(f"stdout is not one JSON document: {out!r} (stderr {err!r})")
        return code, data
