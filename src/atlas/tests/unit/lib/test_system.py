"""Atlas | Tests | Packages | System.

Unit tests for OS normalization and system identification.
"""

from unittest.mock import patch

import pytest

from atlas.lib import system


@pytest.mark.parametrize(
    "raw_os,expected",
    [
        ("Linux", "Linux"),
        ("linux", "Linux"),
        ("Windows", "Windows"),
        ("win32", "Windows"),
        ("FreeBSD", "BSD"),
        ("OpenBSD", "BSD"),
        ("NetBSD", "BSD"),
        ("DragonFly", "BSD"),
        ("bsd", "BSD"),
        ("Darwin", "Macos"),
        ("macos", "Macos"),
        ("mac", "Macos"),
        ("SunOS", "SOLARIS"),
        ("sunos", "SOLARIS"),
        ("solaris", "SOLARIS"),
        ("illumos", "SOLARIS"),
    ],
)
def test_normalize_os_key(raw_os: str, expected: str) -> None:
    """Verify raw OS identifiers normalize to their correct config keys."""
    assert system.normalize_os_key(raw_os) == expected


def test_get_os_key_solaris() -> None:
    """Verify get_os_key returns SOLARIS when platform.system is SunOS."""
    with patch("platform.system", return_value="SunOS"):
        assert system.get_os_key() == "SOLARIS"


def test_get_os_key_macos() -> None:
    """Verify get_os_key returns Macos when platform.system is Darwin."""
    with patch("platform.system", return_value="Darwin"):
        assert system.get_os_key() == "Macos"


def test_is_junction_non_windows() -> None:
    """Verify is_junction returns False on non-Windows platforms."""
    with patch("os.name", "posix"):
        assert system.is_junction("/some/path") is False


def test_is_junction_windows_detection() -> None:
    """Verify is_junction identifies reparse points on Windows."""
    from unittest.mock import MagicMock

    mock_stat = MagicMock()
    mock_stat.st_reparse_tag = 0xA0000003
    mock_stat.st_file_attributes = 1024

    with patch("os.name", "nt"):
        with patch("os.path.isjunction", return_value=True, create=True):
            assert system.is_junction("C:\\dummy\\junction") is True

    with patch("os.name", "nt"), patch.object(
        system.os.path, "isjunction", None, create=True
    ):
        with patch("os.lstat", return_value=mock_stat):
            assert system.is_junction("C:\\dummy\\junction") is True


@pytest.mark.parametrize(
    "env_var",
    ["SWAYSOCK", "I3SOCK", "HYPRLAND_INSTANCE_SIGNATURE", "BSPWM_SOCKET"],
)
def test_is_tiling_wm_detects_runtime_env_vars(
    monkeypatch: pytest.MonkeyPatch, env_var: str
) -> None:
    """Detect tiling WMs from compositor runtime sockets without XDG vars."""
    monkeypatch.setattr("sys.platform", "linux")
    monkeypatch.delenv("XDG_CURRENT_DESKTOP", raising=False)
    monkeypatch.delenv("XDG_SESSION_DESKTOP", raising=False)
    monkeypatch.delenv("DESKTOP_SESSION", raising=False)
    for var in (
        "SWAYSOCK",
        "I3SOCK",
        "HYPRLAND_INSTANCE_SIGNATURE",
        "BSPWM_SOCKET",
    ):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv(env_var, "active")

    assert system.is_tiling_window_manager() is True


def test_is_tiling_wm_avoids_substring_false_positives(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Token matching avoids false positives on desktop names."""
    monkeypatch.setattr("sys.platform", "linux")
    for var in (
        "SWAYSOCK",
        "I3SOCK",
        "HYPRLAND_INSTANCE_SIGNATURE",
        "BSPWM_SOCKET",
    ):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "package-desktop")
    monkeypatch.delenv("XDG_SESSION_DESKTOP", raising=False)
    monkeypatch.delenv("DESKTOP_SESSION", raising=False)

    assert system.is_tiling_window_manager() is False


def test_is_tiling_wm_detects_x11_ewmh_name_inside_sandbox(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Detect X11 tiling WMs via EWMH when sandbox strips session vars."""
    monkeypatch.setattr("sys.platform", "linux")
    for var in (
        "SWAYSOCK",
        "I3SOCK",
        "HYPRLAND_INSTANCE_SIGNATURE",
        "BSPWM_SOCKET",
        "XDG_CURRENT_DESKTOP",
        "XDG_SESSION_DESKTOP",
        "DESKTOP_SESSION",
    ):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setattr(system, "_query_x11_wm_name", lambda: "i3")

    assert system.is_tiling_window_manager() is True


def test_is_tiling_wm_ignores_floating_x11_ewmh_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Floating EWMH window managers (e.g. Xfwm4) remain non-tiling."""
    monkeypatch.setattr("sys.platform", "linux")
    for var in (
        "SWAYSOCK",
        "I3SOCK",
        "HYPRLAND_INSTANCE_SIGNATURE",
        "BSPWM_SOCKET",
        "XDG_CURRENT_DESKTOP",
        "XDG_SESSION_DESKTOP",
        "DESKTOP_SESSION",
    ):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setattr(system, "_query_x11_wm_name", lambda: "xfwm4")

    assert system.is_tiling_window_manager() is False
