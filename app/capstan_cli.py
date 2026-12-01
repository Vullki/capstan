"""`capstan`: Capstan from the terminal (built as capstan-cli.exe; the Store alias and the
installer's bin\\capstan.exe both run it)."""
from __future__ import annotations

import os
import sys

# Installed build (PyInstaller): the app's files sit in sys._MEIPASS; from source, next to this file.
HERE = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# A `capstan download --here` session runs each download in its own process, and the installed
# build has no python.exe, so it starts itself again with --worker (same as Capstan.exe).
if __name__ == "__main__" and len(sys.argv) > 2 and sys.argv[1] == "--worker":
    from core import worker
    sys.argv = [sys.argv[0], sys.argv[2]]
    sys.exit(worker.main())

from cli.main import run  # noqa: E402

if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
