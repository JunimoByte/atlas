"""Atlas | Packages | Chrome.

Windows 10 and Windows 11 DWM title-bar, Mica backdrop, and Qt styling
helpers.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import logging
import sys
from enum import IntEnum
from types import MappingProxyType
from typing import Optional

from atlas.compatibility.qt import QtCore, QtGui, QtWidgets

# =============================================================================
# LOGGING
# =============================================================================

LOGGER = logging.getLogger(__name__)

# =============================================================================
# CONSTANTS
# =============================================================================

_WINDOWS_BUILD_FEATURES = MappingProxyType(
    {
        "dark_titlebar": 17763,
        "win11_style": 22000,
        "mica_backdrop": 22621,
    }
)

_DWMWA_USE_IMMERSIVE_DARK_MODE = (20, 19)
_DWMWA_SYSTEMBACKDROP_TYPE = 38
_DWMWA_WINDOW_CORNER_PREFERENCE = 33


class SystemBackdropType(IntEnum):
    """System backdrop types for Windows 11 22H2+."""

    AUTO = 0
    DISABLE = 1
    MAINWINDOW = 2  # Mica (Standard)
    TRANSIENTWINDOW = 3  # Acrylic
    TABBEDWINDOW = 4  # Mica Alt


class WindowCornerPreference(IntEnum):
    """Window corner preferences for Windows 11 21H2+."""

    DEFAULT = 0
    DONOTROUND = 1
    ROUND = 2
    ROUNDSMALL = 3


_WINDOWS_LIGHT_STYLE = """
    QWidget#MainDialog {
        color: #000000;
        background-color: #ffffff;
    }
"""

_WINDOWS_DARK_STYLE = """
    QWidget#MainDialog, QMessageBox {
        background-color: #1e1e1e;
    }
    QLabel {
        color: white;
    }
"""

_WINDOWS_DARK_BUTTON_STYLE = """
    QPushButton {
        background-color: #333;
        color: white;
        border: 1px solid rgba(255, 255, 255, 0.2);
        padding: 2px;
        min-width: 68px;
        min-height: 15px;
    }
    QPushButton:hover { background-color: #444; }
    QPushButton:pressed { background-color: #222; }
    QPushButton:focus { outline: none; border: 1px solid #888; }
"""

_WINDOWS_10_PROGRESS_STYLE = """
    QProgressBar {
        border: 1px solid #555;
        background-color: #2b2b2b;
        text-align: center;
        color: white;
        height: 12px;
    }
"""

# =============================================================================
# WINDOWS CHROME MANAGEMENT
# =============================================================================


def is_windows_platform() -> bool:
    """Return True when running on Windows."""
    return sys.platform == "win32" and hasattr(sys, "getwindowsversion")


class WindowsChromeManager:
    """Manages Windows DWM API interactions for native window chrome."""

    @classmethod
    def supports(cls, feature: str) -> bool:
        """Return whether current Windows build supports a named feature."""
        min_build = _WINDOWS_BUILD_FEATURES.get(feature)
        if min_build is None:
            return False
        return (cls._windows_build() or 0) >= min_build

    @staticmethod
    def _windows_build() -> Optional[int]:
        """Return the Windows build number, or None when unavailable."""
        if not is_windows_platform():
            return None
        try:
            return int(sys.getwindowsversion().build)
        except (AttributeError, TypeError, ValueError):
            return None

    @staticmethod
    def _set_dwm_int(window, attribute: int, value: int) -> None:
        """Set an integer DWM attribute via ctypes."""
        try:
            import ctypes

            dwmapi = ctypes.windll.dwmapi

            dwmapi.DwmSetWindowAttribute.argtypes = [
                ctypes.c_void_p,  # hwnd
                ctypes.c_int,     # dwAttribute
                ctypes.c_void_p,  # pvAttribute
                ctypes.c_int,     # cbAttribute
            ]
            dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long

            dwm_value = ctypes.c_int(value)
            result = dwmapi.DwmSetWindowAttribute(
                int(window.winId()),
                attribute,
                ctypes.byref(dwm_value),
                ctypes.sizeof(dwm_value),
            )
            if result not in (0, None):
                LOGGER.debug(
                    "DWM rejected %d (HRESULT %#x)", attribute, int(result)
                )
        except Exception as error:
            LOGGER.debug("DWM attribute %d unavailable: %s", attribute, error)

    @classmethod
    def apply_chrome(cls, window, dark: bool) -> None:
        """Apply title-bar colour, window corners, and system backdrop."""
        for attr in _DWMWA_USE_IMMERSIVE_DARK_MODE:
            cls._set_dwm_int(window, attr, int(dark))

        if cls.supports("win11_style"):
            cls._set_dwm_int(
                window,
                _DWMWA_WINDOW_CORNER_PREFERENCE,
                WindowCornerPreference.ROUND,
            )

        if cls.supports("mica_backdrop"):
            cls._set_dwm_int(
                window,
                _DWMWA_SYSTEMBACKDROP_TYPE,
                SystemBackdropType.MAINWINDOW,
            )


class WindowsThemer:
    """Handles applying the appropriate theme on Windows 10 and 11."""

    @classmethod
    def apply(cls, window, theme: str) -> None:
        """Apply native Windows 11 theme support or the Windows 10 style."""
        try:
            dark = theme == "Dark"
            if cls._supports_native():
                cls._apply_native(window, dark)
            else:
                try:
                    WindowsChromeManager.apply_chrome(window, dark)
                except Exception:
                    LOGGER.error(
                        "Failed to apply Windows DWM chrome", exc_info=True
                    )
                window.setStyleSheet(cls._legacy_style(theme))
        except Exception:
            LOGGER.error("Failed to apply Windows theme", exc_info=True)

    @classmethod
    def _supports_native(cls) -> bool:
        """Check if Qt runtime can follow the Windows 11 colour scheme."""
        if not WindowsChromeManager.supports("win11_style"):
            return False
        try:
            hints = QtGui.QGuiApplication.styleHints()
            return bool(hints and hasattr(hints, "setColorScheme"))
        except Exception:
            LOGGER.error(
                "Unexpected error checking native Windows support",
                exc_info=True,
            )
            return False

    @classmethod
    def _apply_native(cls, window, dark: bool) -> None:
        """Let Qt 6.8+ follow Windows 11 natively."""
        app = QtWidgets.QApplication.instance()
        if app and hasattr(app, "setStyle"):
            try:
                if "windows11" in [
                    s.lower() for s in QtWidgets.QStyleFactory.keys()
                ]:
                    app.setStyle("windows11")
            except Exception as error:
                LOGGER.debug("Could not apply windows11 style: %s", error)

        hints = QtGui.QGuiApplication.styleHints()
        if hints and hasattr(hints, "setColorScheme"):
            hints.setColorScheme(QtCore.Qt.ColorScheme.Unknown)

        window.setStyleSheet("")
        WindowsChromeManager.apply_chrome(window, dark)

    @staticmethod
    def _legacy_style(theme: str) -> str:
        """Return the Windows 10 fallback stylesheet."""
        if theme == "Light":
            return _WINDOWS_LIGHT_STYLE
        style = _WINDOWS_DARK_STYLE + _WINDOWS_DARK_BUTTON_STYLE
        if WindowsChromeManager.supports("win11_style"):
            return style + "QPushButton { border-radius: 4px; }"
        return style + _WINDOWS_10_PROGRESS_STYLE
