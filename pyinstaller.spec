# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Subtitld offline-translate add-on.

Produces `dist/translate-offline-addon/` — a self-contained --onedir bundle
holding the launcher binary (`translate-offline-addon[.exe]`) plus the bundled
CTranslate2 + SentencePiece runtimes. No system Python, no torch.

Run from the addon root:

    pyinstaller pyinstaller.spec --noconfirm

The release workflow zips `dist/translate-offline-addon/` together with
manifest.json / LICENSE / README.md into the platform-tagged archive that
Subtitld's AddonsDialog installs.
"""

# ruff: noqa: F821  # PyInstaller injects Analysis/PYZ/EXE/COLLECT at runtime.

from __future__ import annotations

import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules

SPEC_ROOT = Path(SPECPATH).resolve()

# CTranslate2 and SentencePiece ship compiled extension modules + shared
# libraries next to their Python packages; collect them explicitly so the
# frozen bundle can import them.
binaries = collect_dynamic_libs('ctranslate2') + collect_dynamic_libs('sentencepiece')
hiddenimports = (
    ['ctranslate2', 'sentencepiece']
    + collect_submodules('ctranslate2')
)

a = Analysis(
    [str(SPEC_ROOT / 'translate_offline' / '__main__.py')],
    pathex=[str(SPEC_ROOT)],
    binaries=binaries,
    datas=[],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # The add-on speaks stdio JSON only — no GUI, no science stack, no torch.
        'PySide6', 'PyQt6', 'PyQt5',
        'tkinter', 'Tkinter', '_tkinter',
        'matplotlib', 'pandas', 'scipy',
        'torch', 'tensorflow', 'stanza',
    ],
    noarchive=False,
)


# Strip the bundled libexpat: PyInstaller copies the build host's copy, which
# on modern Ubuntu is linked against expat >= 2.6 (exposes
# XML_SetReparseDeferralEnabled). Older systems lack that symbol and libpython
# then fails to load. Removing our copy lets the dynamic linker use the
# system expat (present on every distro). No-op on macOS / Windows.
def _drop_bundled_libexpat(entries):
    keep = []
    for entry in entries:
        base = os.path.basename(entry[0] if entry else '')
        if base.startswith('libexpat.so') or base.startswith('libexpat.dylib'):
            continue
        keep.append(entry)
    return keep


a.binaries = _drop_bundled_libexpat(a.binaries)

pyz = PYZ(a.pure, a.zipped_data)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='translate-offline-addon',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,  # stdio protocol — no window.
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='translate-offline-addon',
)
