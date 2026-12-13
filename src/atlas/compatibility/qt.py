"""Atlas | Compatibility | Qt.

Unified Qt API layer. Detects and binds to the available
Qt implementation (PyQt6 or PyQt5) at import time.

All Atlas modules must import Qt classes through this
module rather than importing directly from PyQt.

Usage::

    from atlas.compatibility.qt import QtCore
    from atlas.compatibility.qt import QtGui
    from atlas.compatibility.qt import QtWidgets
"""

# =============================================================================
# IMPORTS
# =============================================================================

import logging
import os
import sys
from typing import Optional

from atlas.lib.system import (
    is_flatpak,
    is_kde_session,
    is_legacy_linux_distro,
    is_posix_desktop,
    is_tiling_window_manager,
)

# =============================================================================
# LOGGING
# =============================================================================

LOGGER = logging.getLogger(__name__)


# =============================================================================
# LINUX ENVIRONMENT CONFIGURATION
# =============================================================================


def _isolate_frozen_var(
    name: str, allowed_prefix: Optional[str] = None
) -> None:
    """Strip external plugin/module entries while saving *_ORIG."""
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


def _configure_frozen_linux_environment() -> None:
    """Suppress GIO module conflicts when running as a frozen binary.

    PyInstaller bundles GLib from the build system (Ubuntu 20.04). On
    newer distros (Ubuntu 22.04+), GIO tries to load system modules
    compiled against a newer GLib, producing ``undefined symbol``
    errors. Setting ``GIO_MODULE_DIR`` to an empty string prevents GIO
    from searching the system module directory entirely.

    ``NO_AT_BRIDGE`` silences the ATK accessibility-bridge signature
    mismatch warning that appears on GNOME 46+ desktops.

    Only applied when the process is a frozen PyInstaller build so
    development runs are unaffected.

    """
    if not is_posix_desktop():
        return
    if not getattr(sys, "frozen", False):
        return

    try:
        os.environ.setdefault("GIO_MODULE_DIR", "")
        os.environ.setdefault("NO_AT_BRIDGE", "1")
        if not is_flatpak():
            meipass = getattr(sys, "_MEIPASS", None)
            if meipass:
                _isolate_frozen_var("QT_QPA_PLATFORM_PLUGIN_PATH", meipass)
                _isolate_frozen_var("QT_PLUGIN_PATH", meipass)
            _isolate_frozen_var("GTK_MODULES")
            _isolate_frozen_var("GTK3_MODULES")
            if os.environ.get("DISPLAY"):
                # Ubuntu 20.04 GTK3 crashes on GNOME 40+ Wayland looking up
                # the removed xsettings 'antialiasing' key; keep GDK on X11.
                os.environ.setdefault("GDK_BACKEND", "x11")
        LOGGER.debug(
            "Frozen Linux: GIO_MODULE_DIR, NO_AT_BRIDGE, and plugin/GTK "
            "isolation configured."
        )
    except Exception:
        LOGGER.error(
            "Failed to configure frozen Linux environment", exc_info=True
        )


def _should_use_xcb_default() -> bool:
    """Return True when XCB should be selected as the default Qt backend.

    Keeps X11/XWayland (``xcb``) for X11-only and headless sessions,
    PyInstaller-frozen Linux bundles with ``DISPLAY``, non-Linux POSIX
    systems, tiling window managers, and older Linux distributions where
    native Qt Wayland theming is inconsistent. Allows native Wayland on
    non-frozen modern non-tiling Wayland desktops, pure-Wayland sessions
    without ``DISPLAY``, and inside Flatpak sandboxes.
    """
    wayland_display = bool(os.environ.get("WAYLAND_DISPLAY"))
    x11_display = bool(os.environ.get("DISPLAY"))
    if not wayland_display:
        return True
    if not x11_display or is_flatpak():
        return False
    if getattr(sys, "frozen", False):
        return True
    if not sys.platform.startswith("linux"):
        return True
    return is_tiling_window_manager() or is_legacy_linux_distro()


def _configure_linux_environment() -> None:
    """Configure Qt platform and desktop theme defaults on POSIX systems.

    Preserves explicit ``QT_QPA_PLATFORM`` and ``QT_QPA_PLATFORMTHEME``
    overrides. Inside Flatpak KDE sessions, defaults
    ``QT_QPA_PLATFORMTHEME`` to ``kde`` so the sandbox inherits Plasma
    colors and widget styles.
    """
    if not is_posix_desktop():
        return

    if (
        is_flatpak()
        and is_kde_session()
        and not os.environ.get("QT_QPA_PLATFORMTHEME")
    ):
        os.environ["QT_QPA_PLATFORMTHEME"] = "kde"
        LOGGER.debug(
            "QT_QPA_PLATFORMTHEME set to 'kde' for Flatpak KDE session."
        )

    if os.environ.get("QT_QPA_PLATFORM"):
        return

    if _should_use_xcb_default():
        os.environ["QT_QPA_PLATFORM"] = "xcb"
        LOGGER.debug("QT_QPA_PLATFORM set to 'xcb' for POSIX session.")


_configure_frozen_linux_environment()
_configure_linux_environment()

# =============================================================================
# QT BINDING RESOLUTION
# =============================================================================

QT_API: str
"""Name of the active Qt binding ('PyQt6' or 'PyQt5')."""

try:
    from PyQt6 import QtCore, QtGui, QtWidgets

    QT_API = "PyQt6"
except ImportError:
    try:
        # Shadowing the PyQt6 names above is intentional: whichever
        # branch succeeds exports QtCore/QtGui/QtWidgets to callers.
        from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: F401

        QT_API = "PyQt5"
    except ImportError as error:
        raise ImportError(
            "Atlas requires PyQt6 or PyQt5. Neither package was found."
        ) from error

LOGGER.debug("Qt binding resolved: %s", QT_API)

__all__ = ["QT_API", "QtCore", "QtGui", "QtWidgets"]
