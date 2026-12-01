"""Hugging Face login shared by the window's Settings and `capstan login`."""
from __future__ import annotations

import os


def whoami() -> str | None:
    """Who requests go out as (an HF_TOKEN variable wins over the saved token). None if nobody."""
    try:
        from huggingface_hub import whoami as _who
        return _who().get("name")
    except Exception:
        return None


def login(token: str) -> dict:
    """Save a Hugging Face token, the same way `hf auth login` does (the installed app has no hf CLI)."""
    token = (token or "").strip()
    if not token.startswith("hf_"):
        return {"error": "That isn't a Hugging Face token: they start with hf_."}
    from huggingface_hub import login as _login, whoami as _who
    try:
        name = _who(token=token).get("name")
    except Exception:
        return {"error": "Hugging Face didn't accept that token. Check it at huggingface.co/settings/tokens."}
    _login(token=token, add_to_git_credential=False, skip_if_logged_in=False)
    return {"user": whoami() or name}


def logout() -> dict:
    """Remove the active saved token only. huggingface_hub's logout() would also delete
    every named token the hf CLI keeps, for every tool on the machine."""
    from huggingface_hub import constants
    try:
        os.remove(constants.HF_TOKEN_PATH)
    except FileNotFoundError:
        pass   # nothing saved: already logged out
    return {"user": whoami()}
