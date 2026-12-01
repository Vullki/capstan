"""1.6.0: `capstan` entry, output rules, exit codes and the inspect commands."""
import io
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))

from clihelp import CliTestBase  # noqa: E402
from cli import main as cli_main, render  # noqa: E402
from core import account, machine, store  # noqa: E402
import version  # noqa: E402

SNAP = {"gpu": {"name": "RTX 3060", "total": 12 * 1024 ** 3, "used": 2 * 1024 ** 3, "free": 10 * 1024 ** 3,
                "users": [{"name": "Ollama", "bytes": 1024 ** 3}]},
        "ram": {"total": 16 * 1024 ** 3, "available": 8 * 1024 ** 3},
        "drives": [{"drive": "D:", "total": 1000 * 1024 ** 3, "free": 55 * 1024 ** 3}]}


class EntryTest(CliTestBase):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(machine, "snapshot", return_value=SNAP)
        p.start()
        self.addCleanup(p.stop)

    def test_bare_prints_commands(self):
        code, out, _ = self.run_cli()
        self.assertEqual(code, 0)
        for name in ("status", "machine", "library", "doctor", "settings", "login", "commands"):
            self.assertIn(name, out)

    def test_version_json(self):
        code, data = self.run_json("version")
        self.assertEqual(code, 0)
        self.assertEqual(data["version"], version.VERSION)
        self.assertEqual(data["install_kind"], "source")

    def test_status_json_keys(self):
        with mock.patch.object(account, "whoami", return_value="dvrrk"):
            code, data = self.run_json("status")
        self.assertEqual(code, 0)
        for k in ("version", "install_kind", "window_running", "queue", "hf_user", "data_dir", "download_root"):
            self.assertIn(k, data)
        self.assertFalse(data["window_running"])
        self.assertEqual(set(data["queue"]), {"queued", "running", "paused", "error", "done"})

    def test_machine_json(self):
        code, data = self.run_json("machine")
        self.assertEqual(code, 0)
        self.assertEqual(data["gpu"]["name"], "RTX 3060")

    def test_unknown_command_is_2(self):
        code, out, err = self.run_cli("frobnicate")
        self.assertEqual(code, 2)

    def test_bad_option_json_error_object(self):
        code, data = self.run_json("check")          # missing the repo argument
        self.assertEqual(code, 2)
        self.assertEqual(data["error"]["code"], "usage")

    def test_commands_json_lists_every_command(self):
        code, data = self.run_json("commands")
        names = {c["name"] for c in data["commands"]}
        self.assertEqual(code, 0)
        self.assertLessEqual({"status", "machine", "version", "library", "rm", "settings", "login", "logout",
                              "whoami", "doctor", "help", "commands"}, names)
        rm = next(c for c in data["commands"] if c["name"] == "rm")
        self.assertIn("--yes", [a["name"] for a in rm["args"]])

    def test_help_for_a_command(self):
        code, out, _ = self.run_cli("help", "rm")
        self.assertEqual(code, 0)
        self.assertIn("Recycle Bin", out)


class SettingsTest(CliTestBase):
    def test_settings_set_validates(self):
        code, data = self.run_json("settings", "set", "judge", "maybe")
        self.assertEqual(code, 2)
        self.assertIn("free", data["error"]["message"])

    def test_unknown_key_is_2(self):
        self.assertEqual(self.run_json("settings", "set", "colour", "red")[0], 2)

    def test_settings_round_trip(self):
        self.assertEqual(self.run_json("settings", "set", "context", "16384")[0], 0)
        code, data = self.run_json("settings", "get", "context")
        self.assertEqual((code, data), (0, {"context": 16384}))
        self.assertEqual(store.settings()["context"], 16384)

    def test_bool_and_roots(self):
        self.run_json("settings", "set", "verify", "false")
        self.run_json("settings", "set", "extra_roots", f"{self.tmp};{self.tmp}\\x")
        s = store.settings()
        self.assertIs(s["verify"], False)
        self.assertEqual(s["extra_roots"], [self.tmp, self.tmp + "\\x"])


class LibraryTest(CliTestBase):
    def model(self, name):
        root = store.settings()["download_root"]
        os.makedirs(root, exist_ok=True)
        p = os.path.join(root, name)
        with open(p, "wb") as f:
            f.write(b"GGUF" + b"\0" * 100)
        return p

    def test_library_lists_models(self):
        self.model("a-Q4_K_M.gguf")
        code, data = self.run_json("library")
        self.assertEqual(code, 0)
        self.assertEqual([m["name"] for m in data["models"]], ["a-Q4_K_M.gguf"])

    def test_rm_needs_yes(self):
        p = self.model("b.gguf")
        code, data = self.run_json("rm", p)
        self.assertEqual(code, 2)
        self.assertIn("--yes", data["error"]["message"])
        self.assertTrue(os.path.exists(p))

    def test_rm_unknown_path_is_3(self):
        self.assertEqual(self.run_json("rm", os.path.join(self.tmp, "nope.gguf"), "--yes")[0], 3)

    def test_rm_refuses_non_model_files(self):
        p = os.path.join(self.tmp, "notes.txt")
        open(p, "w").close()
        self.assertEqual(self.run_json("rm", p, "--yes")[0], 2)
        self.assertTrue(os.path.exists(p))

    def test_rm_recycles(self):
        p = self.model("c.gguf")
        with mock.patch.object(store, "recycle", return_value=True) as rec:
            code, data = self.run_json("rm", p, "--yes")
        self.assertEqual(code, 0)
        rec.assert_called_once_with(os.path.abspath(p))
        self.assertTrue(data["recycled"])

    def test_utf8_stdout(self):
        self.model("نموذج→Q4.gguf")
        raw = io.BytesIO()
        cp = io.TextIOWrapper(raw, encoding="cp1252")
        with mock.patch.object(sys, "stdout", cp), mock.patch.object(sys, "stderr", io.StringIO()):
            code = cli_main.run(["library"])
            sys.stdout.flush()
        self.assertEqual(code, 0)
        self.assertIn("نموذج→Q4.gguf", raw.getvalue().decode("utf-8"))


class AccountTest(CliTestBase):
    def test_login_reads_stdin_not_args(self):
        self.assertEqual(self.run_json("login", "hf_abc")[0], 2)
        with mock.patch.object(account, "login", return_value={"user": "dvrrk"}) as lg:
            code, data = self.run_json("login", stdin="hf_secret\n")
        self.assertEqual((code, data), (0, {"user": "dvrrk"}))
        lg.assert_called_once_with("hf_secret")

    def test_login_failure_is_5_and_never_echoes_token(self):
        with mock.patch.object(account, "login", return_value={"error": "Hugging Face didn't accept that token."}):
            code, out, err = self.run_cli("login", "--json", stdin="hf_secret\n")
        self.assertEqual(code, 5)
        self.assertNotIn("hf_secret", out + err)

    def test_whoami(self):
        with mock.patch.object(account, "whoami", return_value=None):
            self.assertEqual(self.run_json("whoami"), (0, {"user": None}))


class DoctorTest(CliTestBase):
    def test_doctor_reports_checks_and_paths(self):
        with mock.patch.object(machine, "gpu", return_value=SNAP["gpu"]), \
             mock.patch("cli.inspect._hub_reachable", return_value=(True, "200")), \
             mock.patch.object(account, "whoami", return_value=None):
            code, data = self.run_json("doctor")
        names = {c["name"] for c in data["checks"]}
        self.assertLessEqual({"gpu", "webview2", "data_dir_writable", "hub_reachable", "token", "pipe", "builds"}, names)
        self.assertEqual(data["paths"]["data_dir"], self.tmp)
        self.assertIn(code, (0, 1))

    def test_doctor_fails_when_hub_unreachable(self):
        with mock.patch("cli.inspect._hub_reachable", return_value=(False, "timed out")), \
             mock.patch.object(account, "whoami", return_value=None):
            code, data = self.run_json("doctor")
        self.assertEqual(code, 1)
        self.assertFalse(next(c for c in data["checks"] if c["name"] == "hub_reachable")["ok"])


class RenderTest(unittest.TestCase):
    def test_gb(self):
        self.assertEqual(render.gb(2 * 1024 ** 3), "2.0 GB")
        self.assertEqual(render.gb(84 * 1024 ** 2), "84 MB")
        self.assertEqual(render.gb(None), "?")


if __name__ == "__main__":
    unittest.main()
