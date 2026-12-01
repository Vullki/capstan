"""1.6.0: `capstan upgrade` and core/upgrade.py."""
import hashlib
import io
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))

from clihelp import CliTestBase  # noqa: E402
from core import service, upgrade  # noqa: E402
import version  # noqa: E402

RELEASE = {"tag_name": "v9.9.9", "html_url": "https://github.com/Vullki/capstan/releases/tag/v9.9.9",
           "assets": [{"name": "Capstan-9.9.9-Setup.exe", "browser_download_url": "https://example.invalid/Setup.exe",
                       "digest": "sha256:" + "ab" * 32},
                      {"name": "notes.txt", "browser_download_url": "https://example.invalid/n", "digest": None}]}


class CoreTest(unittest.TestCase):
    def test_newer_compares_numbers(self):
        self.assertTrue(upgrade.newer("1.10.0", "1.9.9"))
        self.assertFalse(upgrade.newer("1.6.0", "1.6.0"))
        self.assertFalse(upgrade.newer("1.5.1", "1.6.0"))

    def test_latest_parses_digest(self):
        with mock.patch.object(upgrade, "_get_json", return_value=RELEASE):
            r = upgrade.latest()
        self.assertEqual(r["version"], "9.9.9")
        self.assertEqual(r["setup"]["sha256"], "ab" * 32)
        self.assertEqual(r["setup"]["name"], "Capstan-9.9.9-Setup.exe")


class CommandTest(CliTestBase):
    def latest(self, ver="9.9.9", sha="ab" * 32):
        return {"version": ver, "url": "https://github.com/Vullki/capstan/releases/tag/v" + ver,
                "setup": {"name": f"Capstan-{ver}-Setup.exe", "url": "https://example.invalid/Setup.exe", "sha256": sha}}

    def test_up_to_date(self):
        with mock.patch.object(upgrade, "latest", return_value=self.latest(version.VERSION)):
            code, data = self.run_json("upgrade")
        self.assertEqual(code, 0)
        self.assertFalse(data["update_available"])

    def test_store_kind_gives_instructions_only(self):
        with mock.patch.object(upgrade, "latest", return_value=self.latest()), \
             mock.patch("cli.upgrade.install_kind", return_value="store"), \
             mock.patch.object(upgrade, "download") as dl:
            code, data = self.run_json("upgrade", "--yes")
        self.assertEqual(code, 0)
        self.assertTrue(data["update_available"])
        self.assertIn("9PDMZQ06VL6B", data["how"])
        dl.assert_not_called()

    def test_installer_without_yes_only_reports(self):
        with mock.patch.object(upgrade, "latest", return_value=self.latest()), \
             mock.patch("cli.upgrade.install_kind", return_value="installer"), \
             mock.patch.object(upgrade, "download") as dl:
            code, data = self.run_json("upgrade")
        self.assertEqual(code, 0)
        self.assertIn("--yes", data["how"])
        dl.assert_not_called()

    def test_installer_refuses_hash_mismatch(self):
        body = b"not the real setup"
        with mock.patch.object(upgrade, "latest", return_value=self.latest()), \
             mock.patch("cli.upgrade.install_kind", return_value="installer"), \
             mock.patch.object(upgrade, "_fetch", return_value=body), \
             mock.patch.object(upgrade, "run_setup") as run:
            code, data = self.run_json("upgrade", "--yes")
        self.assertEqual(code, 1)
        self.assertEqual(data["error"]["code"], "hash_mismatch")
        run.assert_not_called()

    def test_installer_runs_verified_setup_after_closing_window(self):
        body = b"setup bytes"
        sent = []
        with mock.patch.object(upgrade, "latest", return_value=self.latest(sha=hashlib.sha256(body).hexdigest())), \
             mock.patch("cli.upgrade.install_kind", return_value="installer"), \
             mock.patch.object(upgrade, "_fetch", return_value=body), \
             mock.patch.object(service, "request", lambda c, a=None, timeout=5: sent.append(c) or {"role": "window"}), \
             mock.patch.object(upgrade, "run_setup") as run:
            code, data = self.run_json("upgrade", "--yes")
        self.assertEqual(code, 0)
        self.assertIn("quit", sent)
        path = run.call_args.args[0]
        with open(path, "rb") as f:
            self.assertEqual(f.read(), body)

    def test_missing_digest_is_refused(self):
        with mock.patch.object(upgrade, "latest", return_value=self.latest(sha=None)), \
             mock.patch("cli.upgrade.install_kind", return_value="installer"), \
             mock.patch.object(upgrade, "_fetch") as f:
            code, data = self.run_json("upgrade", "--yes")
        self.assertEqual((code, data["error"]["code"]), (1, "no_checksum"))
        f.assert_not_called()

    def test_offline_is_5(self):
        with mock.patch.object(upgrade, "latest", side_effect=OSError("getaddrinfo failed")):
            self.assertEqual(self.run_json("upgrade")[0], 5)


if __name__ == "__main__":
    unittest.main()
