"""Atlas | Packages | System.

Centralized system identification and OS string normalization.
"""

import ctypes
import ctypes.util
import os
import platform
import re
import sys
from typing import Optional, Set, Tuple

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


def _load_x11_library() -> Optional[ctypes.CDLL]:
    """Load libX11 with EWMH query signatures configured."""
    try:
        lib_name = ctypes.util.find_library("X11") or "libX11.so.6"
        xlib = ctypes.CDLL(lib_name)
    except Exception:
        return None

    c_ulong_p = ctypes.POINTER(ctypes.c_ulong)
    c_int_p = ctypes.POINTER(ctypes.c_int)
    c_void_pp = ctypes.POINTER(ctypes.c_void_p)

    xlib.XOpenDisplay.argtypes = [ctypes.c_char_p]
    xlib.XOpenDisplay.restype = ctypes.c_void_p
    xlib.XCloseDisplay.argtypes = [ctypes.c_void_p]
    xlib.XCloseDisplay.restype = ctypes.c_int
    xlib.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
    xlib.XDefaultRootWindow.restype = ctypes.c_ulong
    xlib.XInternAtom.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_int,
    ]
    xlib.XInternAtom.restype = ctypes.c_ulong
    xlib.XGetWindowProperty.argtypes = [
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.c_ulong,
        ctypes.c_long,
        ctypes.c_long,
        ctypes.c_int,
        ctypes.c_ulong,
        c_ulong_p,
        c_int_p,
        c_ulong_p,
        c_ulong_p,
        c_void_pp,
    ]
    xlib.XGetWindowProperty.restype = ctypes.c_int
    xlib.XFree.argtypes = [ctypes.c_void_p]
    xlib.XFree.restype = ctypes.c_int
    return xlib


def _read_x11_property(
    xlib: ctypes.CDLL,
    display: ctypes.c_void_p,
    window: int,
    atom_name: bytes,
    expected_format: int,
) -> Optional[object]:
    """Read an X11 window property via EWMH, returning int or decoded str."""
    atom = xlib.XInternAtom(display, atom_name, 1)
    if not atom:
        return None

    actual_type = ctypes.c_ulong()
    actual_format = ctypes.c_int()
    nitems = ctypes.c_ulong()
    bytes_after = ctypes.c_ulong()
    prop_ptr = ctypes.c_void_p()

    status = xlib.XGetWindowProperty(
        display,
        window,
        atom,
        0,
        1024,
        0,
        0,  # AnyPropertyType
        ctypes.byref(actual_type),
        ctypes.byref(actual_format),
        ctypes.byref(nitems),
        ctypes.byref(bytes_after),
        ctypes.byref(prop_ptr),
    )
    if status != 0 or not prop_ptr.value:
        return None

    try:
        if actual_format.value != expected_format or nitems.value == 0:
            return None
        if expected_format == 32:
            return int(
                ctypes.cast(prop_ptr, ctypes.POINTER(ctypes.c_ulong))[0]
            )
        if expected_format == 8:
            raw = ctypes.string_at(prop_ptr.value, nitems.value)
            return raw.decode("utf-8", errors="replace").strip().lower()
        return None
    finally:
        xlib.XFree(prop_ptr)


def _query_x11_wm_name() -> str:
    """Query the running X11 window manager's ``_NET_WM_NAME`` via EWMH."""
    xlib = _load_x11_library()
    if xlib is None:
        return ""

    display = xlib.XOpenDisplay(None)
    if not display:
        return ""

    try:
        root = xlib.XDefaultRootWindow(display)
        supporting_win = _read_x11_property(
            xlib, display, root, b"_NET_SUPPORTING_WM_CHECK", 32
        )
        if not isinstance(supporting_win, int) or not supporting_win:
            return ""
        wm_name = _read_x11_property(
            xlib, display, supporting_win, b"_NET_WM_NAME", 8
        )
        return wm_name if isinstance(wm_name, str) else ""
    except Exception:
        return ""
    finally:
        xlib.XCloseDisplay(display)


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
    if _matches_tiling_wm(session):
        return True
    if os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
        return _matches_tiling_wm(_query_x11_wm_name())
    return False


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
