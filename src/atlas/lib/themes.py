"""Atlas | Packages | Themes.

Cross-platform Qt theme detection, Windows chrome delegation, and window
asset loading.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import logging
import os
import site
import sys
from pathlib import Path
from typing import Optional

from atlas.compatibility.qt import (
    QtCore,
    QtGui,
    QtWidgets,
)
from atlas.lib.chrome import (  # noqa: F401
    SystemBackdropType,
    WindowCornerPreference,
    WindowsChromeManager,
    WindowsThemer,
    is_windows_platform,
)

# =============================================================================
# LOGGING
# =============================================================================

LOGGER = logging.getLogger(__name__)

# =============================================================================
# THEME DETECTION
# =============================================================================


class ThemeDetector:
    """Handles detection of the current system theme across platforms."""

    @classmethod
    def detect(cls) -> str:
        """Detect the current system theme.

        Returns:
            str: 'Dark', 'Light', or 'Unknown'.
        """
        if cls._is_windows():
            return cls._query_windows_registry()

        result = cls._query_qt_hints()
        if result != "Unknown":
            return result

        return cls._query_palette()

    @staticmethod
    def _is_windows() -> bool:
        """Return True if running on Windows OS."""
        return is_windows_platform()

    @classmethod
    def _query_windows_registry(cls) -> str:
        """Detect theme from the Windows registry."""
        try:
            import winreg

            reg_path = (
                r"Software\Microsoft\Windows\CurrentVersion"
                r"\Themes\Personalize"
            )
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, reg_path) as key:
                value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")

            return "Dark" if value == 0 else "Light"
        except Exception as error:
            LOGGER.debug(
                "Failed to query Windows registry for theme: %s", error
            )
            return "Light"

    @staticmethod
    def _query_qt_hints() -> str:
        """Detect theme via Qt 6.8+ QStyleHints.colorScheme()."""
        try:
            hints = QtGui.QGuiApplication.styleHints()
            if hints is None:
                return "Unknown"
            scheme = hints.colorScheme()
            if scheme == QtCore.Qt.ColorScheme.Dark:
                return "Dark"
            if scheme == QtCore.Qt.ColorScheme.Light:
                return "Light"
        except (AttributeError, TypeError) as error:
            LOGGER.debug("Qt theme hints unavailable: %s", error)
        except Exception:
            LOGGER.error(
                "Unexpected error in Qt theme detection", exc_info=True
            )
        return "Unknown"

    @staticmethod
    def _query_palette() -> str:
        """Detect theme by measuring app palette background luminance."""
        try:
            app = QtWidgets.QApplication.instance()
            if app is not None:
                bg = app.palette().color(QtGui.QPalette.ColorRole.Window)
                if bg.isValid():
                    return "Dark" if bg.lightness() < 128 else "Light"
        except Exception:
            LOGGER.error("Failed to query Qt palette for theme", exc_info=True)
        return "Unknown"


# =============================================================================
# RESOURCE AND IMAGE UTILITIES
# =============================================================================


class ImageManager:
    """Handles paths and application assets cleanly."""

    @staticmethod
    def _installed_assets_path() -> Optional[str]:
        """Find wheel-installed assets under ``share/atlas/assets``."""
        module_path = Path(os.path.abspath(__file__))
        for parent in module_path.parents:
            assets_dir = parent / "share" / "atlas" / "assets"
            if assets_dir.is_dir():
                return str(assets_dir)
        return None

    @classmethod
    def resource_path(cls, filename: str) -> Optional[str]:
        """Resolve asset path across dev and PyInstaller runs safely."""
        try:
            if getattr(sys, "frozen", False):
                meipass = getattr(sys, "_MEIPASS", None)
                if not meipass:
                    meipass = os.path.dirname(os.path.abspath(sys.executable))
                base_path = os.path.abspath(os.path.join(meipass, "assets"))
            else:
                project_root = os.path.abspath(
                    os.path.join(
                        os.path.dirname(__file__), "..", "..", ".."
                    )
                )
                candidates = [
                    os.path.join(project_root, "assets"),
                    os.path.join(project_root, "src", "atlas", "assets"),
                    cls._installed_assets_path(),
                    os.path.join(sys.prefix, "assets"),
                    os.path.join(sys.prefix, "share", "atlas", "assets"),
                    os.path.join(
                        site.getuserbase(), "share", "atlas", "assets"
                    ),
                    "/app/share/atlas/assets",
                    "/app/assets",
                ]
                base_path = next(
                    (c for c in candidates if c and os.path.isdir(c)),
                    candidates[0],
                )

            full_path = os.path.abspath(os.path.join(base_path, filename))

            if not full_path.startswith(base_path):
                LOGGER.error(
                    "Resource path traversal attempt detected: %s", filename
                )
                return None

            return full_path
        except Exception:
            LOGGER.error(
                "Failed to resolve resource path for '%s'",
                filename,
                exc_info=True,
            )
            return None

    @classmethod
    def apply_backdrop(cls, element) -> None:
        """Set a backdrop image to a widget."""
        from atlas.lib.system import is_posix_desktop

        if is_posix_desktop():
            LOGGER.debug("POSIX desktop detected. Backdrop disabled.")
            return
        try:
            image_path = cls.resource_path("images/Backdrop.png")
            if image_path is None or not os.path.exists(image_path):
                LOGGER.warning(
                    "Backdrop image not found or invalid: %s", image_path
                )
                return

            pixmap = QtGui.QPixmap(image_path)
            if pixmap.isNull():
                LOGGER.warning(
                    "Backdrop image could not be loaded: %s", image_path
                )
                return

            element.setPixmap(pixmap)
            element.setScaledContents(True)
        except Exception as error:
            LOGGER.error("Failed to set backdrop: %s", error)

    @classmethod
    def apply_icon(cls, window) -> None:
        """Set the application window icon."""
        try:
            icon_filename = (
                "icons/Icon.ico"
                if ThemeDetector._is_windows()
                else "icons/Icon.svg"
            )
            icon_path = cls.resource_path(icon_filename)

            if icon_path is None or not os.path.exists(icon_path):
                LOGGER.warning("Icon file not found or invalid: %s", icon_path)
                return

            loaded_icon = QtGui.QIcon(icon_path)
            if loaded_icon.isNull():
                LOGGER.warning("Icon could not be loaded: %s", icon_path)
                return

            window.setWindowIcon(loaded_icon)
        except Exception as error:
            LOGGER.error("Failed to set window icon: %s", error)


# =============================================================================
# PUBLIC FACADE
# =============================================================================


def initialize(window) -> None:
    """Initialize the theming system for the application window."""
    if not window:
        LOGGER.warning("No window provided for theme initialization.")
        return

    icon(window)
    backdrop_label = window.findChild(QtWidgets.QLabel, "Backdrop")
    if backdrop_label:
        backdrop(backdrop_label)

    apply(window)

    try:
        hints = QtGui.QGuiApplication.styleHints()
        if hints is not None:

            def _safe_apply():
                try:
                    window.parent()
                    apply(window)
                except RuntimeError:
                    pass

            hints.colorSchemeChanged.connect(
                lambda *_: QtCore.QTimer.singleShot(0, _safe_apply)
            )
        else:
            LOGGER.debug(
                "colorSchemeChanged unavailable; live theme updates disabled."
            )
    except Exception:
        LOGGER.debug("Failed to enable live theme updates", exc_info=True)


def apply(window) -> None:
    """Apply the detected system theme to the provided window."""
    if not window:
        LOGGER.warning("No window provided! Skipping theme application.")
        return

    theme = ThemeDetector.detect()
    if theme == "Unknown":
        theme = "Light"

    if ThemeDetector._is_windows():
        WindowsThemer.apply(window, theme)


def icon(window) -> None:
    """Set the application window icon."""
    ImageManager.apply_icon(window)


def backdrop(element) -> None:
    """Set a backdrop image to a widget."""
    ImageManager.apply_backdrop(element)
