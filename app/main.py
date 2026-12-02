"""Capstan: launch the window."""
from __future__ import annotations

import os
import sys

# Installed build (PyInstaller): the app's files sit in sys._MEIPASS; from source, next to this file.
HERE = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# Each download runs in its own process. From source that is "python -m core.worker";
# the installed build has no python.exe, so it starts itself again with --worker.
if __name__ == "__main__" and len(sys.argv) > 2 and sys.argv[1] == "--worker":
    from core import worker
    sys.argv = [sys.argv[0], sys.argv[2]]
    sys.exit(worker.main())

import webview  # noqa: E402

from api import Api  # noqa: E402
from core import service, store  # noqa: E402
from version import is_packaged as _is_packaged  # noqa: E402

TITLE = "Capstan"
APP_ID = "VULLKI.Capstan"   # must match the shortcut (tools/install-shortcut.ps1)
ICON = os.path.join(HERE, "ui", "assets", "capstan.ico")


def _set_app_id():
    """Own taskbar group and icon, instead of being grouped under Python."""
    if sys.platform == "win32" and not _is_packaged():   # a packaged app already has its own ID
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        except Exception:
            pass


def _set_window_icon(window):
    if sys.platform != "win32" or not os.path.exists(ICON):
        return
    try:
        import ctypes
        u = ctypes.windll.user32
        u.LoadImageW.restype = ctypes.c_void_p
        u.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
        hwnd = None
        try:
            hwnd = int(window.native.Handle.ToInt64())
        except Exception:
            hwnd = u.FindWindowW(None, TITLE)
        if not hwnd:
            return
        big = u.LoadImageW(None, ICON, 1, 256, 256, 0x10)    # IMAGE_ICON, LR_LOADFROMFILE
        small = u.LoadImageW(None, ICON, 1, 32, 32, 0x10)
        u.SendMessageW(hwnd, 0x80, 1, big)     # WM_SETICON, ICON_BIG
        u.SendMessageW(hwnd, 0x80, 0, small)   # ICON_SMALL
    except Exception:
        pass


def claim(open_target: str | None, view: str | None) -> dict:
    """Who owns the download queue when this window starts.

    {"action": "forwarded"}: a Capstan window is already open; it was asked to show itself
    (and open the repo/view), so this process should exit.
    {"action": "own", "handed": [ids]}: this window becomes the owner; a terminal session that
    owned it handed over these paused jobs, to resume once the window is up.
    """
    try:
        r = service.request("ping")
        if r and r.get("role") == "window":
            service.request("show", {"open": open_target, "view": view})
            return {"action": "forwarded"}
        if r and r.get("role") == "cli":
            h = service.request("handover", timeout=30) or {}
            return {"action": "own", "handed": list(h.get("ids") or [])}
    except service.ServiceError:
        pass   # an owner we can't talk to: open anyway rather than leave the user with nothing
    return {"action": "own", "handed": []}


def _bind(owner, tries: int = 50) -> bool:
    """Take the pipe; a terminal that just handed over may need a moment to let go of it."""
    import time
    for _ in range(tries):
        if owner.start():
            return True
        time.sleep(0.1)
    return False


def own_queue(api, owner, c: dict) -> bool:
    """Take the pipe and, if a terminal handed its downloads over, resume them right away
    (not when the window is shown: a minimized start may not be shown for a long time)."""
    if not _bind(owner):
        return False
    api._owner = owner
    if c.get("handed"):
        api._queue.resume_ids(c["handed"])
    return True


def main():
    debug = "--debug" in sys.argv

    def arg(name):
        return sys.argv[sys.argv.index(name) + 1] if name in sys.argv[:-1] else None

    open_target, view = arg("--open"), arg("--view")
    c = claim(open_target, view)
    if c["action"] == "forwarded":
        return
    _set_app_id()
    api = Api(open_target=open_target, view=view)
    owner = service.Owner("window", api._owner_handlers())
    if not own_queue(api, owner, c):
        c = claim(open_target, view)             # lost a race: who has the pipe now?
        if c["action"] == "forwarded":
            return                               # another window
        # A terminal session took it and has just handed its jobs over: start again from the
        # file it saved (nothing ran yet, so the first queue is simply dropped).
        api = Api(open_target=open_target, view=view)
        owner = service.Owner("window", api._owner_handlers())
        own_queue(api, owner, c)
    window = webview.create_window(
        TITLE,
        url=os.path.join(HERE, "ui", "index.html"),
        js_api=api,
        width=1280, height=820, min_size=(980, 640),
        frameless=True, easy_drag=False,
        background_color="#000000",
        text_select=True,
        minimized="--minimized" in sys.argv,
    )
    api.attach(window)

    def closing():
        api._queue.shutdown()
        owner.stop()
        api._owner = None

    window.events.closing += closing
    window.events.shown += lambda: _set_window_icon(window)
    # private_mode: no persistent WebView cache, so an update is never hidden behind stale CSS/JS
    webview.start(debug=debug, http_server=True, private_mode=True,
                  storage_path=os.path.join(store.DATA_DIR, "webview"))


if __name__ == "__main__":
    main()
