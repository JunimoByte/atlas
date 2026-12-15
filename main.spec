# -*- mode: python ; coding: utf-8 -*-

"""
PyInstaller spec file for Atlas application.

- Dynamically collects all submodules in 'backup', 'lib', 'display', and 'ui'
  for hidden imports.
- Includes resources and configuration files.
- Verifies PyQt6 is installed and enforces offline module exclusions.
- On FreeBSD/GhostBSD, automatically adds system site-packages to pathex so
  that pkg-installed PyQt is found and bundled correctly.
"""

import os
import struct
import sys
import tomllib

from PyInstaller.building.build_main import (
    BUNDLE,
    COLLECT,
    EXE,
    PYZ,
    Analysis,
)
from PyInstaller.utils.hooks import collect_data_files

_spec_root = globals().get("SPECPATH") or os.getcwd()
_scripts_dir = os.path.join(_spec_root, "scripts")
if _scripts_dir not in sys.path:
    sys.path.insert(0, _scripts_dir)

from pyinstaller_common import (  # noqa: E402
    build_analysis_config,
    enforce_offline_payload,
)

# PyInstaller builds for the Python interpreter's bitness.
_target_arch = "x64" if struct.calcsize("P") == 8 else "x32"
_portable_name = f"Atlas-{_target_arch}-Portable"
print(f"main.spec: creating {_portable_name}")

# =============================================================================
# ANALYSIS
# =============================================================================

_config = build_analysis_config(
    "main.spec",
    collect_data_files,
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

if sys.platform == 'darwin':
    _spec_dir = globals().get('SPECPATH', '.')
    with open(os.path.join(_spec_dir, 'pyproject.toml'), 'rb') as _f:
        _app_version = tomllib.load(_f)['project']['version']
    _mac_icon = os.path.join(_spec_dir, 'build', 'Icon.icns')
    _icon = _mac_icon if os.path.exists(_mac_icon) else None

    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name='Atlas',
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        upx_exclude=[],
        name='Atlas',
    )
    app = BUNDLE(
        coll,
        name='Atlas.app',
        icon=_icon,
        bundle_identifier='io.github.junimobyte.Atlas',
        info_plist={
            'CFBundleDisplayName': 'Atlas',
            'CFBundleShortVersionString': _app_version,
            'CFBundleVersion': _app_version,
            'NSHighResolutionCapable': True,
            'LSMinimumSystemVersion': '12.0',
        },
    )
else:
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
