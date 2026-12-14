"""Atlas | Packages | System.

Centralized system identification and OS string normalization.
"""

import os
import platform
import re
import sys
from typing import Set, Tuple

POSIX_PLATFORMS: Tuple[str, ...] = (
    "linux",
    "freebsd",
    "openbsd",
    "netbsd",
    "dragonfly",
    "sunos",
)

_TILING_WINDOW_MANAGERS: Set[str] = {
    "amethyst",
    "awesome",
    "berry",
    "bspwm",
    "cage",
    "dwl",
    "dwm",
    "exwm",
    "herbstluftwm",
    "hyprland",
    "i3",
    "leftwm",
    "lspwm",
    "niri",
    "notched",
    "qtile",
    "ratpoison",
    "river",
    "spectrwm",
    "stumpwm",
    "sway",
    "wingo",
    "worm",
    "xmonad",
}

_LINUX_SESSION_VARIABLES: Tuple[str, ...] = (
    "XDG_CURRENT_DESKTOP",
    "XDG_SESSION_DESKTOP",
    "DESKTOP_SESSION",
)

_TILING_WM_ENV_VARS: Tuple[str, ...] = (
    "SWAYSOCK",
    "I3SOCK",
    "HYPRLAND_INSTANCE_SIGNATURE",
    "BSPWM_SOCKET",
)


def normalize_os_key(os_name: str) -> str:
    """Normalize a raw OS string into a stable configuration key.

    Maps BSD variants to 'BSD' and Darwin to 'Macos'.

    Args:
        os_name: Raw OS string (e.g., from platform.system()).

    Returns:
        str: Normalized OS key (e.g. 'Windows', 'Linux', 'Macos', 'BSD').

    """
    sys_name = os_name.strip().lower()

    if (
        sys_name == "bsd"
        or sys_name.endswith("bsd")
        or sys_name == "dragonfly"
    ):
        return "BSD"

    if sys_name in ("sunos", "solaris", "illumos"):
        return "SOLARIS"

    if sys_name in ("darwin", "macos", "mac"):
        return "Macos"

    if sys_name in ("windows", "win32"):
        return "Windows"

    # Windows -> Windows, Linux -> Linux
    return sys_name.capitalize()


def get_os_key() -> str:
    """Return the normalized, capitalized OS name for the current system."""
    return normalize_os_key(platform.system())


def is_junction(path_or_entry: object) -> bool:
    """Return True if path or DirEntry is a Windows directory junction.

    Args:
        path_or_entry: A path string, Path object, or os.DirEntry.

    Returns:
        bool: True if target is an NTFS directory junction or reparse point.
    """
    if os.name != "nt":
        return False

    is_junc = getattr(os.path, "isjunction", None)
    if is_junc is not None:
        try:
            return bool(is_junc(path_or_entry))
        except (OSError, ValueError):
            return False

    try:
        if hasattr(path_or_entry, "stat"):
            st = path_or_entry.stat(follow_symlinks=False)
        else:
            st = os.lstat(str(path_or_entry))
        tag = getattr(st, "st_reparse_tag", 0)
        attrs = getattr(st, "st_file_attributes", 0)
        return bool(tag == 0xA0000003 or (attrs & 0x400))
    except (OSError, ValueError):
        return False


def is_posix_desktop() -> bool:
    """Return True on Linux, BSD, or Solaris-compatible platforms."""
    return sys.platform.startswith(POSIX_PLATFORMS)


def is_flatpak() -> bool:
    """Return True when running inside a Flatpak sandbox."""
    return bool(os.environ.get("FLATPAK_ID"))


def _matches_tiling_wm(raw_name: str) -> bool:
    """Return True if any alphanumeric token names a known tiling WM."""
    tokens = set(re.split(r"[^a-z0-9]+", raw_name.lower()))
    return any(wm in tokens for wm in _TILING_WINDOW_MANAGERS)


def is_tiling_window_manager() -> bool:
    """Return True if the current POSIX session is a known tiling WM."""
    if not is_posix_desktop():
        return False
    if any(os.environ.get(var) for var in _TILING_WM_ENV_VARS):
        return True
    session = " ".join(
        os.environ.get(v, "").lower() for v in _LINUX_SESSION_VARIABLES
    )
    return _matches_tiling_wm(session)


def is_kde_session() -> bool:
    """Return True if the current desktop environment is KDE Plasma."""
    desktop = ":".join(
        os.environ.get(v, "") for v in _LINUX_SESSION_VARIABLES
    ).lower()
    return (
        "kde" in desktop
        or "plasma" in desktop
        or "KDE_SESSION_VERSION" in os.environ
    )
