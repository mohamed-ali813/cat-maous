# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller recipe for Cat Maous on Windows.

Build from the repository root with:

    pyinstaller packaging/windows/cat-maous.spec --noconfirm

The result is ``dist/CatMaous/CatMaous.exe`` plus a ``skins`` folder.  Keeping
it onedir (instead of onefile) makes start-up instant and lets you drop your
own skin JSON files into ``dist/CatMaous/skins``.
"""

from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent.parent  # noqa: F821 - provided by PyInstaller
ICON = ROOT / "assets" / "cat-maous.ico"

a = Analysis(  # noqa: F821
    [str(ROOT / "packaging" / "windows" / "launcher.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[
        (str(ROOT / "skins"), "skins"),
        (str(ROOT / "assets"), "assets"),
    ],
    hiddenimports=["PyQt6.QtSvg", "PyQt6.QtNetwork"],
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        "PyQt6.QtWebEngineCore",
        "PyQt6.QtWebEngineWidgets",
        "PyQt6.QtQuick",
        "PyQt6.QtQml",
        "PyQt6.QtMultimedia",
        "tkinter",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821

exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CatMaous",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(ICON) if ICON.is_file() else None,
)
coll = COLLECT(  # noqa: F821
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="CatMaous",
)
