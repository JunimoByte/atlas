"""Atlas | Packages | System.

Centralized system identification and OS string normalization.
"""

import os
import platform
import sys
from typing import Dict, Optional, Set, Tuple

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

# Minimum major VERSION_ID where native Qt Wayland is treated as baseline.
_LEGACY_WAYLAND_MIN_MAJOR: Dict[str, int] = {
    "ubuntu": 24,
    "pop": 24,
    "linuxmint": 22,
    "debian": 13,
    "fedora": 40,
    "rhel": 10,
    "centos": 10,
    "rocky": 10,
    "almalinux": 10,
    "opensuse-leap": 16,
}

_LEGACY_UBUNTU_CODENAMES: Set[str] = {"bionic", "focal", "jammy"}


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


def is_tiling_window_manager() -> bool:
    """Return True if the current Linux session is a known tiling WM."""
    if not is_posix_desktop():
        return False
    if "SWAYSOCK" in os.environ:
        return True
    session = " ".join(
        os.environ.get(v, "").lower() for v in _LINUX_SESSION_VARIABLES
    )
    return any(wm in session for wm in _TILING_WINDOW_MANAGERS)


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


def read_os_release(path: str = "/etc/os-release") -> Dict[str, str]:
    """Parse key/value pairs from an os-release metadata file."""
    data: Dict[str, str] = {}
    try:
        with open(path, encoding="utf-8") as handle:
            for raw_line in handle:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                data[key.strip()] = value.strip().strip('"').strip("'")
    except OSError:
        return {}
    return data


def _parse_major_version(version_id: str) -> Optional[int]:
    """Extract the leading integer major version from VERSION_ID."""
    head = version_id.strip().split(".", 1)[0]
    if not head.isdigit():
        return None
    return int(head)


def is_legacy_linux_distro(
    os_release: Optional[Dict[str, str]] = None,
) -> bool:
    """Return True when the Linux distro predates reliable Qt Wayland."""
    info = read_os_release() if os_release is None else os_release
    codename = info.get("UBUNTU_CODENAME", "").strip().lower()
    if codename in _LEGACY_UBUNTU_CODENAMES:
        return True
    distro_id = info.get("ID", "").strip().lower()
    min_major = _LEGACY_WAYLAND_MIN_MAJOR.get(distro_id)
    if min_major is None:
        return False
    major = _parse_major_version(info.get("VERSION_ID", ""))
    return major is not None and major < min_major
