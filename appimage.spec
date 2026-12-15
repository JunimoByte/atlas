# -*- mode: python ; coding: utf-8 -*-

"""PyInstaller spec for the Atlas Linux AppImage payload.

This spec intentionally builds *onedir*, not onefile.  The output is placed
directly in an AppImage-compatible AppDir at ``dist/Atlas.AppDir/usr/bin``.
AppImage tools can package that directory without first wrapping and then
extracting a PyInstaller one-file executable at every launch.

``noarchive=True`` also keeps pure Python modules as files in the onedir
payload rather than putting them into PyInstaller's compressed PYZ archive.
That trades a modestly larger AppImage for a simpler runtime layout with no
second application-level decompression layer.
"""

import os
import sys

from PyInstaller.building.build_main import COLLECT, EXE, PYZ, Analysis
from PyInstaller.config import CONF
from PyInstaller.utils.hooks import collect_data_files

_spec_root = globals().get("SPECPATH") or os.getcwd()
_scripts_dir = os.path.join(_spec_root, "scripts")
if _scripts_dir not in sys.path:
    sys.path.insert(0, _scripts_dir)

from pyinstaller_common import (  # noqa: E402
    build_analysis_config,
    enforce_offline_payload,
    prune_unused_qt_binaries,
)

# =============================================================================
# APPIMAGE PAYLOAD
# =============================================================================

_config = build_analysis_config(
    "appimage.spec",
    collect_data_files,
    linux_only_libpython=True,
)

a = Analysis(
    ["src/atlas/main.py"],
    pathex=_config["pathex"],
    binaries=_config["binaries"],
    datas=_config["datas"],
    hiddenimports=_config["hiddenimports"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=_config["excludes"],
    noarchive=True,
    optimize=0,
)

prune_unused_qt_binaries(a, _config["active_qt"])
enforce_offline_payload(a)

pyz = PYZ(a.pure)

# Do not pass binaries or data files here: COLLECT writes those as normal
# files in the AppDir. Passing them to EXE would recreate a one-file payload.
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="atlas",
    debug=False,
    bootloader_ignore_signals=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)

# COLLECT intentionally accepts only a basename and silently discards parent
# directories. Point its distpath at the AppDir's ``usr`` directory first, so
# the output lands at exactly ``dist/Atlas.AppDir/usr/bin/atlas``.
CONF["distpath"] = os.path.join(CONF["distpath"], "Atlas.AppDir", "usr")

# linuxdeploy/appimagetool expect the program below usr/bin in an AppDir.
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="bin",
)
