"""1.5.0: what the installed (frozen) build relies on."""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import api as api_mod  # noqa: E402
from core import downloads, fonts  # noqa: E402


class WorkerCmdTest(unittest.TestCase):
    def test_source_runs_the_module(self):
        with mock.patch.object(sys, "frozen", False, create=True):
            self.assertEqual(downloads.worker_cmd("{}")[1:], ["-m", "core.worker", "{}"])

    def test_frozen_starts_itself_with_worker_flag(self):
        with mock.patch.object(sys, "frozen", True, create=True):
            self.assertEqual(downloads.worker_cmd("{}"), [sys.executable, "--worker", "{}"])


class FontsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.new, self.old = os.path.join(self.tmp, "new"), os.path.join(self.tmp, "old")
        os.makedirs(self.old)
        self.p = [mock.patch.object(fonts, "FONTS_DIR", self.new), mock.patch.object(fonts, "_OLD_DIR", self.old)]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()
        shutil.rmtree(self.tmp)

    def test_old_files_are_copied_to_the_data_folder(self):
        with open(os.path.join(self.old, "Satoshi-400.woff2"), "wb") as f:
            f.write(b"wOF2" + b"\0" * 2000)
        self.assertEqual(fonts.missing(), [500, 700])
        self.assertEqual(fonts.present(), [400])
        self.assertTrue(fonts.data()["400"].startswith("d09GMg"))   # base64 of "wOF2"

    def test_tiny_files_dont_count(self):
        os.makedirs(self.new)
        with open(fonts.path(500), "wb") as f:
            f.write(b"x")
        self.assertEqual(fonts.present(), [])


class HfLoginTest(unittest.TestCase):
    def test_rejects_non_tokens_without_a_network_call(self):
        a = api_mod.Api.__new__(api_mod.Api)
        with mock.patch("huggingface_hub.whoami") as who:
            r = a.hf_login("not-a-token")
        self.assertIn("hf_", r["error"])
        who.assert_not_called()

    def test_logout_removes_only_the_active_token(self):
        from huggingface_hub import constants
        tmp = tempfile.mkdtemp()
        try:
            active, stored = os.path.join(tmp, "token"), os.path.join(tmp, "stored_tokens")
            for p in (active, stored):
                with open(p, "w") as f:
                    f.write("x")
            a = api_mod.Api.__new__(api_mod.Api)
            with mock.patch.object(constants, "HF_TOKEN_PATH", active), \
                 mock.patch.object(api_mod.Api, "_whoami", return_value=None):
                self.assertEqual(a.hf_logout(), {"user": None})
                self.assertEqual(a.hf_logout(), {"user": None})   # twice: already logged out is fine
            self.assertFalse(os.path.exists(active))
            self.assertTrue(os.path.exists(stored))              # the hf CLI's other tokens stay
        finally:
            shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main()


ROOT = os.path.join(os.path.dirname(__file__), "..")


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


class CliPackagingTest(unittest.TestCase):
    """1.6.0: capstan-cli.exe beside Capstan.exe, a Store alias, and the installer's bin on PATH."""

    def test_spec_builds_two_exes(self):
        spec = _read("packaging", "capstan.spec")
        self.assertIn('name="capstan-cli"', spec)
        self.assertIn("console=True", spec)
        self.assertIn("capstan_cli.py", spec)
        for mod in ("cli.inspect", "cli.models", "cli.queue", "cli.upgrade"):
            self.assertIn(mod, spec)            # imported by name at run time: PyInstaller can't see them

    def test_manifest_has_alias(self):
        # The Store rejects a second <Application> with AppListEntry="none" (a "headless app" needs a
        # waiver), so the alias sits on the main app and points at capstan-cli.exe by itself.
        import xml.etree.ElementTree as ET
        root = ET.fromstring(_read("packaging", "msix", "AppxManifest.xml"))
        apps = [a for a in root.iter() if a.tag.endswith("}Application")]
        self.assertEqual([a.get("Id") for a in apps], ["Capstan"])
        app = apps[0]
        self.assertEqual(app.get("Executable"), "Capstan.exe")
        self.assertFalse([e for e in root.iter() if e.get("AppListEntry") == "none"])
        ext = next(e for e in app.iter() if e.get("Category") == "windows.appExecutionAlias")
        self.assertEqual(ext.get("Executable"), "capstan-cli.exe")
        alias = next(e for e in ext.iter() if e.tag.endswith("}ExecutionAlias"))
        self.assertEqual(alias.get("Alias"), "capstan.exe")

    def test_iss_adds_bin_to_user_path(self):
        iss = _read("packaging", "installer", "capstan.iss")
        self.assertIn("ChangesEnvironment=yes", iss)
        self.assertIn('Name: "addtopath"', iss)
        self.assertIn(r"{app}\bin", iss)
        self.assertIn("Environment", iss)
        self.assertIn("CurUninstallStepChanged", iss)   # the PATH entry goes away on uninstall

    def test_cli_entry_handles_worker_flag(self):
        src = _read("app", "capstan_cli.py")
        self.assertIn('sys.argv[1] == "--worker"', src)
        self.assertIn("worker.main()", src)

    def test_launcher_forwards_raw_args_and_exit_code(self):
        cs = _read("packaging", "launcher", "capstan.cs")
        self.assertIn("capstan-cli.exe", cs)
        self.assertIn("Environment.CommandLine", cs)
        self.assertIn("ExitCode", cs)
        self.assertIn("SetConsoleCtrlHandler", cs)

