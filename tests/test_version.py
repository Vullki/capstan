"""1.6.0: one VERSION for the window, the CLI and the build, and which build is running."""
import os
import re
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import api as api_mod  # noqa: E402
import version  # noqa: E402


class VersionTest(unittest.TestCase):
    def test_version_is_semver(self):
        self.assertRegex(version.VERSION, r"^\d+\.\d+\.\d+$")

    def test_api_reports_same_version(self):
        self.assertEqual(api_mod.VERSION, version.VERSION)


class InstallKindTest(unittest.TestCase):
    def test_kind_source(self):
        with mock.patch.object(sys, "frozen", False, create=True), \
             mock.patch.object(version, "is_packaged", return_value=False):
            self.assertEqual(version.install_kind(), "source")

    def test_kind_installer(self):
        with mock.patch.object(sys, "frozen", True, create=True), \
             mock.patch.object(version, "is_packaged", return_value=False):
            self.assertEqual(version.install_kind(), "installer")

    def test_kind_store(self):
        with mock.patch.object(sys, "frozen", True, create=True), \
             mock.patch.object(version, "is_packaged", return_value=True):
            self.assertEqual(version.install_kind(), "store")

    def test_this_test_run_is_not_packaged(self):
        self.assertFalse(version.is_packaged())


if __name__ == "__main__":
    unittest.main()
