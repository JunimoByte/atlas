# -*- mode: python ; coding: utf-8 -*-

"""
PyInstaller spec file for Atlas application.

- Dynamically collects all submodules in 'backup', 'lib', 'display', and 'ui'
  for hidden imports.
- Includes resources and configuration files.
- Detects which Qt binding is installed at build time and excludes the other
  to prevent PyInstaller's 'multiple Qt bindings' error.
- On FreeBSD/GhostBSD, automatically adds system site-packages to pathex so
  that pkg-installed PyQt is found and bundled correctly.
"""

import os
import struct
import sys

from PyInstaller.building.build_main import EXE, PYZ, Analysis
from PyInstaller.utils.hooks import collect_data_files

_spec_root = globals().get("SPECPATH") or os.getcwd()
_scripts_dir = os.path.join(_spec_root, "scripts")
if _scripts_dir not in sys.path:
    sys.path.insert(0, _scripts_dir)

from pyinstaller_common import (  # noqa: E402
    build_analysis_config,
    enforce_offline_payload,
)

# PyInstaller builds for the Python interpreter's bitness. This works on
# Windows 7 with Python 3.8 as well as current Windows releases.
_target_arch = "x86_64" if struct.calcsize("P") == 8 else "x86"
_portable_name = f"Atlas-{_target_arch}-Portable"
print(f"main.spec: creating {_portable_name}")

# =============================================================================
# ANALYSIS
# =============================================================================

_config = build_analysis_config(
    "main.spec",
    collect_data_files,
    linux_only_libpython=False,
)

a = Analysis(
    ['src/atlas/main.py'],
    pathex=_config['pathex'],
    binaries=_config['binaries'],
    datas=_config['datas'],
    hiddenimports=_config['hiddenimports'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=_config['excludes'],
    noarchive=False,
    optimize=0,
)

enforce_offline_payload(a)

pyz = PYZ(a.pure)

# =============================================================================
# EXECUTABLE
# =============================================================================

_icon = 'assets/icons/Icon.ico' if sys.platform == 'win32' else None

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name=_portable_name,
    debug=False,
    onefile=True,
    bootloader_ignore_signals=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=_icon,
)
