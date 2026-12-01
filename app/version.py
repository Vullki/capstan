"""Capstan's version (the one place it lives) and which build is running."""
from __future__ import annotations

import sys

VERSION = "1.5.1"


def is_packaged() -> bool:
    """True inside the Microsoft Store (MSIX) package, where Windows owns the app's identity."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        n = ctypes.c_uint32(0)
        # ERROR_INSUFFICIENT_BUFFER (122) = has a package; APPMODEL_ERROR_NO_PACKAGE (15700) = doesn't
        return ctypes.windll.kernel32.GetCurrentPackageFullName(ctypes.byref(n), None) == 122
    except Exception:
        return False


def install_kind() -> str:
    """"store" (Microsoft Store package), "installer" (GitHub Setup.exe) or "source" (python)."""
    if is_packaged():
        return "store"
    return "installer" if getattr(sys, "frozen", False) else "source"
