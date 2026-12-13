"""Atlas | Packages | Environment.

Qt-free environment sanitization and frozen bundle isolation helpers.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import os
import sys
from typing import Dict, Optional

# =============================================================================
# CONSTANTS
# =============================================================================

SANITIZED_ENV_VARS = (
    "LD_LIBRARY_PATH",
    "QT_PLUGIN_PATH",
    "QT_QPA_PLATFORM_PLUGIN_PATH",
    "QT_QPA_PLATFORM",
    "QT_STYLE_OVERRIDE",
    "QML_IMPORT_PATH",
    "QML2_IMPORT_PATH",
    "GIO_MODULE_DIR",
    "NO_AT_BRIDGE",
    "GDK_BACKEND",
    "GTK_MODULES",
    "GTK3_MODULES",
)

OPTIONAL_ORIG_VARS = (
    "XDG_DATA_DIRS",
    "GDK_PIXBUF_MODULE_FILE",
    "GDK_PIXBUF_MODULEDIR",
    "GTK_PATH",
    "GTK_EXE_PREFIX",
    "GTK_IM_MODULE_FILE",
    "GI_TYPELIB_PATH",
    "QT_QPA_PLATFORMTHEME",
)

# =============================================================================
# FUNCTIONS
# =============================================================================


def isolate_frozen_var(
    name: str, allowed_prefix: Optional[str] = None
) -> None:
    """Strip external plugin or module entries while saving ``*_ORIG``."""
    val = os.environ.get(name)
    if not val:
        return
    if allowed_prefix:
        norm_prefix = os.path.abspath(allowed_prefix).rstrip(os.sep)
        prefix_sep = norm_prefix + os.sep
        parts = [entry for entry in val.split(os.pathsep) if entry]
        kept = [
            entry
            for entry in parts
            if os.path.abspath(entry) == norm_prefix
            or os.path.abspath(entry).startswith(prefix_sep)
        ]
        if len(kept) == len(parts):
            return
        os.environ.setdefault(f"{name}_ORIG", val)
        if kept:
            os.environ[name] = os.pathsep.join(kept)
        else:
            os.environ.pop(name, None)
        return
    os.environ.setdefault(f"{name}_ORIG", val)
    os.environ.pop(name, None)


def get_clean_desktop_environment() -> Dict[str, str]:
    """Sanitize environment variables for spawning external desktop tools.

    Frozen builds (PyInstaller/AppImage) and Atlas runtime settings
    modify variables such as ``LD_LIBRARY_PATH``, ``QT_PLUGIN_PATH``,
    ``QT_QPA_PLATFORM``, and ``GIO_MODULE_DIR``. If inherited by system
    utilities like ``xdg-open`` or KDE Dolphin, these overrides can cause
    ABI mismatches, missing platform plugins, or crashes.

    Returns:
        Dict[str, str]: A cleaned copy of ``os.environ``.

    """
    env = os.environ.copy()

    # Restore saved *_ORIG values when present; otherwise strip Atlas/bundle
    # overrides while leaving untouched host variables (e.g. NixOS/DE theme)
    # intact.
    for var in SANITIZED_ENV_VARS:
        orig_key = f"{var}_ORIG"
        if orig_key in env:
            env[var] = env.pop(orig_key)
        else:
            env.pop(var, None)

    for var in OPTIONAL_ORIG_VARS:
        orig_key = f"{var}_ORIG"
        if orig_key in env:
            env[var] = env.pop(orig_key)

    if getattr(sys, "frozen", False):
        for var in ("PYTHONPATH", "PYTHONHOME", "_MEIPASS2"):
            env.pop(var, None)

    return env
