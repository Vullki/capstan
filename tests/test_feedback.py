"""1.7.0: the Feedback button opens the shared VULLKI feedback page (vullki.com/feedback/)."""
import os
import re
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import api  # noqa: E402
from core import feedback  # noqa: E402
from version import VERSION  # noqa: E402

UI = os.path.join(os.path.dirname(__file__), "..", "app", "ui")


class LinkTest(unittest.TestCase):
    def test_link_names_the_tool_and_version(self):
        self.assertEqual(feedback.link("1.7.0"), "https://vullki.com/feedback/?tool=capstan&v=1.7.0")

    def test_plus_in_a_version_is_escaped(self):
        # A raw "+" in a query string reads as a space, which the page would refuse.
        self.assertEqual(feedback.link("1.7.0+dev"), "https://vullki.com/feedback/?tool=capstan&v=1.7.0%2Bdev")

    def test_a_version_the_page_would_refuse_is_left_off(self):
        for bad in ("", None, "1.7.0 beta", "1.7.0/x", "x" * 25, "1.7.0&tool=other"):
            with self.subTest(bad=bad):
                self.assertEqual(feedback.link(bad), "https://vullki.com/feedback/?tool=capstan")

    def test_longest_allowed_version_is_kept(self):
        v = "1" * 24
        self.assertEqual(feedback.link(v), f"https://vullki.com/feedback/?tool=capstan&v={v}")

    def test_the_real_version_passes_the_pages_rule(self):
        self.assertRegex(VERSION, r"\A[0-9A-Za-z.+\-]{1,24}\Z")
        self.assertIn(f"v={VERSION}", feedback.link(VERSION))


class BridgeTest(unittest.TestCase):
    def test_feedback_opens_the_page_in_the_browser(self):
        bridge = api.Api.__new__(api.Api)   # no window or queue needed
        with mock.patch.object(api.webbrowser, "open") as opened:
            self.assertTrue(bridge.feedback())
        opened.assert_called_once_with(f"https://vullki.com/feedback/?tool=capstan&v={VERSION}")


class WindowTest(unittest.TestCase):
    def test_rail_has_a_feedback_button_that_is_not_a_view(self):
        html = open(os.path.join(UI, "index.html"), encoding="utf-8").read()
        rail = re.search(r'<nav class="rail".*?</nav>', html, re.S).group(0)
        btn = re.search(r"<button[^>]*data-feedback[^>]*>.*?</button>", rail, re.S)
        self.assertIsNotNone(btn, "no Feedback button in the rail")
        self.assertIn("Feedback", btn.group(0))
        self.assertNotIn("data-view", btn.group(0))
        # It sits above Settings, so it shows from every view.
        self.assertLess(rail.index("data-feedback"), rail.index('data-view="settings"'))

    def test_view_switching_ignores_the_feedback_button(self):
        js = open(os.path.join(UI, "app.js"), encoding="utf-8").read()
        self.assertNotIn("$$('.rail__btn').forEach", js)   # every view loop is limited to [data-view]
        self.assertIn("call('feedback')", js)


if __name__ == "__main__":
    unittest.main()
