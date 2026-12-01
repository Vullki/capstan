# PyInstaller spec: builds dist/Capstan/ (one folder: Capstan.exe, capstan-cli.exe, _internal/).
# Run through packaging/build.ps1, which also makes the installer and the MSIX.
import os
import re

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
APP = os.path.join(ROOT, "app")
UI = os.path.join(APP, "ui")

# The whole UI folder, except Satoshi: its licence forbids redistribution, so the
# app downloads it on first run instead (app/core/fonts.py).
datas = []
for folder, _dirs, files in os.walk(UI):
    for name in files:
        if re.match(r"Satoshi-.*\.woff2", name) or name.endswith((".tmp", ".part")):
            continue
        rel = os.path.relpath(folder, APP)
        datas.append((os.path.join(folder, name), rel))
datas.append((os.path.join(ROOT, "LICENSE"), "."))
datas.append((os.path.join(ROOT, "THIRD_PARTY_NOTICES.md"), "."))

a = Analysis(
    [os.path.join(APP, "main.py")],
    pathex=[APP],
    datas=datas,
    hiddenimports=["core.worker"],
    excludes=["tkinter", "pydoc_data", "test"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Capstan",
    icon=os.path.join(UI, "assets", "capstan.ico"),
    version=os.path.join(SPECPATH, "build", "version_info.txt"),
    console=False,
    upx=False,
)

# The `capstan` command: a console exe beside the window app, sharing _internal/. It can't be
# called capstan.exe there (Windows names are case-insensitive): the Store alias and the
# installer's bin\capstan.exe launcher give it its short name.
b = Analysis(
    [os.path.join(APP, "capstan_cli.py")],
    pathex=[APP],
    hiddenimports=["core.worker", "cli.inspect", "cli.models", "cli.queue", "cli.upgrade"],
    excludes=["tkinter", "pydoc_data", "test", "webview"],
    noarchive=False,
)
pyz_cli = PYZ(b.pure)
exe_cli = EXE(
    pyz_cli,
    b.scripts,
    [],
    exclude_binaries=True,
    name="capstan-cli",
    icon=os.path.join(UI, "assets", "capstan.ico"),
    version=os.path.join(SPECPATH, "build", "version_info_cli.txt"),
    console=True,
    upx=False,
)
coll = COLLECT(exe, exe_cli, a.binaries, a.datas, b.binaries, b.datas, name="Capstan", upx=False)
