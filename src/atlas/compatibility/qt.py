"""Atlas | Compatibility | Qt.

Unified PyQt6 compatibility layer and POSIX/Wayland backend selection.

All Atlas modules must import Qt classes through this module rather than
importing directly from PyQt6.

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

from atlas.lib.environment import isolate_frozen_var
from atlas.lib.system import (
    is_flatpak,
    is_kde_session,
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


def _configure_frozen_linux_environment() -> None:
    """Isolate frozen PyInstaller bundles from incompatible host plugins.

    Suppresses external GIO/ATK modules, Qt plugin paths outside
    ``sys._MEIPASS``, and host GTK modules so AppImages built on Ubuntu
    24.04 LTS+ run safely across newer Linux distributions.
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
                isolate_frozen_var("QT_QPA_PLATFORM_PLUGIN_PATH", meipass)
                isolate_frozen_var("QT_PLUGIN_PATH", meipass)
            isolate_frozen_var("GTK_MODULES")
            isolate_frozen_var("GTK3_MODULES")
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

    Prefers native Wayland on modern Linux desktops (both native and
    Ubuntu 24.04+ AppImage/Flatpak builds) as well as pure-Wayland
    sessions without ``DISPLAY``. Falls back to ``xcb`` for X11-only or
    headless sessions, non-Linux POSIX systems with XWayland, and tiling
    window managers when ``DISPLAY`` is available.
    """
    wayland_display = bool(os.environ.get("WAYLAND_DISPLAY"))
    x11_display = bool(os.environ.get("DISPLAY"))
    if not wayland_display:
        return True
    if not x11_display or is_flatpak():
        return False
    if not sys.platform.startswith("linux"):
        return True
    return is_tiling_window_manager()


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

QT_API: str = "PyQt6"
"""Name of the active Qt binding ('PyQt6')."""

try:
    from PyQt6 import QtCore, QtGui, QtWidgets
except ImportError as error:
    raise ImportError("Atlas requires PyQt6.") from error

LOGGER.debug("Qt binding resolved: %s", QT_API)

__all__ = ["QT_API", "QtCore", "QtGui", "QtWidgets"]
