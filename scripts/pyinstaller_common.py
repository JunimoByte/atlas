"""Shared PyInstaller build configuration and offline policy checks."""

import glob
import importlib
import os
import pkgutil
import site
import subprocess
import sys
import sysconfig
from typing import Any, Callable, Dict, List, Optional, Tuple

_QT6_PLUGIN_SUBDIRS = (
    "Qt6/plugins/styles",
    "Qt6/plugins/platformthemes",
    "Qt6/plugins/platforms",
    "Qt6/plugins/iconengines",
    "Qt6/plugins/imageformats",
    "Qt6/plugins/wayland-decoration-client",
    "Qt6/plugins/xcbglintegrations",
    "Qt6/plugins/wayland-graphics-integration-client",
)

_UNUSED_QT_MODULES = (
    "QtWebEngineWidgets",
    "QtWebEngineCore",
    "QtWebKit",
    "QtWebKitWidgets",
    "QtMultimedia",
    "QtNetwork",
    "QtNetworkAuth",
    "QtSql",
    "QtTest",
    "QtTextToSpeech",
    "QtWebSockets",
    "QtOpenGL",
    "QtSerialPort",
    "QtSensors",
    "QtNfc",
    "QtQuick",
    "QtQml",
    "Qt3DCore",
    "Qt3DRender",
    "Qt3DInput",
    "Qt3DLogic",
    "Qt3DExtras",
    "QtBluetooth",
    "QtPositioning",
    "QtPrintSupport",
    "QtQuickWidgets",
    "QtRemoteObjects",
    "QtSerialBus",
    "QtWebChannel",
)

_OFFLINE_MODULE_PREFIXES = (
    "PyQt5.QtNetwork",
    "PyQt5.QtNetworkAuth",
    "PyQt5.QtWebEngine",
    "PyQt5.QtWebKit",
    "PyQt5.QtWebSockets",
    "PyQt5.QtBluetooth",
    "PyQt5.QtRemoteObjects",
    "PyQt5.QtWebChannel",
    "PyQt6.QtNetwork",
    "PyQt6.QtNetworkAuth",
    "PyQt6.QtWebEngine",
    "PyQt6.QtWebSockets",
    "PyQt6.QtBluetooth",
    "PyQt6.QtRemoteObjects",
    "PyQt6.QtWebChannel",
    "socket",
    "ssl",
    "http",
    "ftplib",
    "imaplib",
    "poplib",
    "smtplib",
    "telnetlib",
    "nntplib",
    "wsgiref",
)

_OFFLINE_BINARY_MARKERS = tuple(
    f"{prefix}{cap}"
    for prefix in ("Qt", "Qt5", "Qt6")
    for cap in (
        "WebEngine",
        "WebKit",
        "WebSockets",
        "Bluetooth",
        "RemoteObjects",
        "WebChannel",
    )
)

_STANDARD_LIBRARY_EXCLUDES = (
    "tkinter",
    "unittest",
    "pytest",
    "doctest",
    "distutils",
    "setuptools",
    "email",
    "sqlite3",
    "concurrent",
    "http",
    "xml",
    "html",
    "pydoc",
    "socket",
    "ssl",
    "pdb",
    "optparse",
    "getopt",
    "fractions",
    "decimal",
    "statistics",
    "hashlib",
    "hmac",
    "secrets",
    "ftplib",
    "imaplib",
    "poplib",
    "smtplib",
    "telnetlib",
    "nntplib",
    "cgi",
    "cgitb",
    "wsgiref",
    "mimetypes",
)

_POSIX_SYSTEM_PLATFORMS = (
    "freebsd",
    "openbsd",
    "netbsd",
    "dragonfly",
    "sunos",
)


def _valid_lib(path: str, is_64: bool) -> bool:
    """Validate that candidate shared library matches target bitness."""
    if is_64 and any(
        sub in path
        for sub in ("/lib32", "i386-linux-gnu", "i686-linux-gnu")
    ):
        return False
    return os.path.isfile(path)


def _find_libpython_ldconfig(
    spec_name: str, py_ver: str, is_64: bool
) -> Optional[List[Tuple[str, str]]]:
    """Locate libpython shared library via ``ldconfig -p``."""
    try:
        out = subprocess.check_output(
            ["ldconfig", "-p"], text=True, stderr=subprocess.DEVNULL
        )
    except Exception:
        return None

    for line in out.splitlines():
        if f"libpython{py_ver}" in line and "=>" in line:
            candidate = os.path.realpath(line.split("=>")[-1].strip())
            if _valid_lib(candidate, is_64):
                print(f"{spec_name}: libpython -> {candidate}")
                return [(candidate, ".")]
    return None


def find_libpython(
    spec_name: str, linux_only: bool = False
) -> List[Tuple[str, str]]:
    """Bundle ``libpython*.so`` for POSIX builds via ldconfig/glob."""
    if linux_only:
        if not sys.platform.startswith("linux"):
            return []
    elif sys.platform in ("win32", "darwin"):
        return []

    is_64 = sys.maxsize > 2**32
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}"
    from_ldconfig = _find_libpython_ldconfig(spec_name, py_ver, is_64)
    if from_ldconfig is not None:
        return from_ldconfig

    libdir = sysconfig.get_config_var("LIBDIR") or ""
    if is_64:
        search_dirs = (
            libdir,
            "/usr/lib64",
            "/usr/lib/x86_64-linux-gnu",
            "/usr/lib/aarch64-linux-gnu",
            "/usr/local/lib",
            "/usr/lib",
        )
    else:
        search_dirs = (
            libdir,
            "/usr/lib32",
            "/usr/lib/i386-linux-gnu",
            "/usr/local/lib",
            "/usr/lib",
        )

    for directory in filter(None, search_dirs):
        pattern = os.path.join(directory, f"libpython{py_ver}*.so*")
        for match in sorted(glob.glob(pattern)):
            real = os.path.realpath(match)
            if _valid_lib(real, is_64):
                print(f"{spec_name}: libpython -> {real}")
                return [(real, ".")]
    return []


def collect_bsd_extra_paths(spec_name: str) -> List[str]:
    """Return system site-packages paths needed on BSD/Solaris builds."""
    extra_paths: List[str] = []
    if not sys.platform.startswith(_POSIX_SYSTEM_PLATFORMS):
        return extra_paths

    for scheme in ("posix_prefix", "posix_user"):
        candidate = sysconfig.get_path("platlib", scheme)
        if candidate and candidate not in extra_paths:
            extra_paths.append(candidate)
    for site_dir in site.getsitepackages():
        if site_dir not in extra_paths:
            extra_paths.append(site_dir)

    if extra_paths:
        print(f"{spec_name}: BSD detected - adding to pathex: {extra_paths}")
    return extra_paths


def detect_qt_binding(spec_name: str) -> Tuple[str, str]:
    """Return ``(active_qt, excluded_qt)`` based on installed bindings."""
    try:
        import PyQt6.QtCore  # noqa: F401

        active_qt, excluded_qt = "PyQt6", "PyQt5"
    except ImportError:
        active_qt, excluded_qt = "PyQt5", "PyQt6"

    print(f"{spec_name}: bundling {active_qt}, excluding {excluded_qt}")
    return active_qt, excluded_qt


def collect_submodules(package_name: str) -> List[str]:
    """Recursively collect every importable submodule in ``package_name``."""
    hidden: List[str] = []
    try:
        package = importlib.import_module(package_name)
        for _, modname, _ in pkgutil.walk_packages(
            package.__path__, package.__name__ + "."
        ):
            hidden.append(modname)
    except Exception as error:
        print(
            f"Warning: failed to collect submodules for {package_name}: "
            f"{error}"
        )
    return hidden


def collect_datas(
    active_qt: str, collect_data_files_fn: Callable[..., List[Tuple[str, str]]]
) -> List[Tuple[str, str]]:
    """Collect application assets, configs, and optional Qt6 plugin dirs."""
    datas: List[Tuple[str, str]] = [
        ("assets/icons/*", "assets/icons"),
        ("assets/images/*", "assets/images"),
        ("configs/*", "configs"),
        ("pyproject.toml", "."),
    ]
    if active_qt != "PyQt6":
        return datas

    for subdir in _QT6_PLUGIN_SUBDIRS:
        try:
            collected = collect_data_files_fn("PyQt6", subdir=subdir)
            datas.extend(
                entry
                for entry in collected
                if "libqgtk3" not in entry[0].lower()
            )
        except Exception:
            pass
    return datas


def build_excludes(excluded_qt: str) -> List[str]:
    """Build PyInstaller module exclusion list honoring offline policy."""
    return (
        [excluded_qt]
        + [
            f"{binding}.{module}"
            for binding in ("PyQt5", "PyQt6")
            for module in _UNUSED_QT_MODULES
        ]
        + list(_STANDARD_LIBRARY_EXCLUDES)
    )


def build_analysis_config(
    spec_name: str,
    collect_data_files_fn: Callable[..., List[Tuple[str, str]]],
    linux_only_libpython: bool = False,
) -> Dict[str, Any]:
    """Assemble shared Analysis parameters for Atlas PyInstaller specs."""
    active_qt, excluded_qt = detect_qt_binding(spec_name)
    hiddenimports: List[str] = []
    for package_name in (
        "atlas.backup",
        "atlas.compatibility",
        "atlas.lib",
        "atlas.display",
        "atlas.ui",
    ):
        hiddenimports.extend(collect_submodules(package_name))

    return {
        "pathex": ["src"] + collect_bsd_extra_paths(spec_name),
        "binaries": find_libpython(spec_name, linux_only=linux_only_libpython),
        "datas": collect_datas(active_qt, collect_data_files_fn),
        "hiddenimports": hiddenimports,
        "excludes": build_excludes(excluded_qt),
    }


_GTK_PRUNE_MARKERS = ("libqgtk3", "libgtk-3", "libgdk-3")


def prune_gtk3_plugin(analysis: Any) -> None:
    """Drop Qt's GTK3 platformtheme and GTK3 shared libs from Linux bundles.

    AppImage uses Qt's Fusion style plus ``libqxdgdesktopportal.so`` for
    portal-backed dark/light schemes rather than linking Ubuntu 20.04
    ``libgtk-3`` (which crashes against modern GNOME GSettings/GTK modules).
    """
    analysis.binaries = [
        entry
        for entry in analysis.binaries
        if not any(m in entry[0].lower() for m in _GTK_PRUNE_MARKERS)
    ]
    analysis.datas = [
        entry
        for entry in analysis.datas
        if not any(m in entry[0].lower() for m in _GTK_PRUNE_MARKERS)
    ]


def _is_blocked_module(path: str) -> bool:
    """Return True if an analysis entry belongs to a network module."""
    normalized_path = path.replace("\\", ".").replace("/", ".")
    return any(
        normalized_path == prefix or normalized_path.startswith(prefix + ".")
        for prefix in _OFFLINE_MODULE_PREFIXES
    )


def enforce_offline_payload(analysis: Any) -> None:
    """Fail the build if a blocked network-capable component is collected."""
    payload_paths = [entry[0] for entry in analysis.pure + analysis.binaries]
    blocked_modules = sorted(
        path for path in payload_paths if _is_blocked_module(path)
    )
    blocked_payload = sorted(
        path
        for path in payload_paths
        if any(
            marker.lower() in path.lower()
            for marker in _OFFLINE_BINARY_MARKERS
        )
    )
    if blocked_modules or blocked_payload:
        blocked = blocked_modules + blocked_payload
        raise SystemExit(
            "Offline packaging policy blocked: " + ", ".join(blocked)
        )
