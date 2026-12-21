"""The Feedback button: one link to the shared VULLKI feedback page.

Nothing is sent from Capstan. The link opens in the user's own browser, and the page sends nothing
until they press Send. The page itself offers Praise, Bug, Idea and Concern, an optional reply
email, "Copy for GitHub" and an email fallback, so the app needs only this link.
"""
from __future__ import annotations

import re
from urllib.parse import urlencode

PAGE = "https://vullki.com/feedback/"
TOOL = "capstan"
# The page refuses any other version string, so a version outside this is left off the link.
_VERSION = re.compile(r"[0-9A-Za-z.+\-]{1,24}")


def link(version: str | None = None) -> str:
    """The feedback page for Capstan, naming this version when the page would accept it."""
    query = {"tool": TOOL}
    if version and _VERSION.fullmatch(version):
        query["v"] = version
    return f"{PAGE}?{urlencode(query)}"
