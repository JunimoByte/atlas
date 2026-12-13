"""Atlas | Tests | Unit | BSD Compatibility.

Comprehensive unit tests verifying BSD subsystem behavior across
FreeBSD, OpenBSD, NetBSD, and DragonFly BSD environments.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from atlas.backup import profile
from atlas.compatibility import qt
from atlas.lib import browsers, directories, integration, permissions, system

# =============================================================================
# FIXTURES
# =============================================================================


@pytest.fixture(autouse=True)
def init_test_environment() -> None:
    """Ensure browser configuration is loaded before each test."""
    browsers.verify_entries()
    yield


# =============================================================================
# TESTS — SYSTEM NORMALIZATION
# =============================================================================


@pytest.mark.parametrize(
    "bsd_flavor",
    ["FreeBSD", "OpenBSD", "NetBSD", "DragonFly", "freebsd", "openbsd"],
)
def test_bsd_os_normalization(bsd_flavor: str) -> None:
    """Verify all BSD platform variants normalize to the 'BSD' config key."""
    assert system.normalize_os_key(bsd_flavor) == "BSD"


# =============================================================================
# TESTS — DOWNLOADS RESOLUTION ON BSD
# =============================================================================


def test_bsd_downloads_resolution_via_user_dirs(tmp_path: Path) -> None:
    """Verify Downloads resolution on BSD respects XDG user-dirs."""
    config_dir = tmp_path / ".config"
    config_dir.mkdir(parents=True)
    custom_downloads = tmp_path / "BSDDownloads"

    dirs_file = config_dir / "user-dirs.dirs"
    dirs_file.write_text(
        f'XDG_DOWNLOAD_DIR="{custom_downloads}"\n',
        encoding="utf-8",
    )

    with patch("platform.system", return_value="FreeBSD"), patch.dict(
        os.environ, {"XDG_CONFIG_HOME": str(config_dir)}
    ):
        resolved = directories.get_downloads_dir()
        assert resolved == custom_downloads.resolve()
        assert resolved.exists()


def test_bsd_downloads_resolution_fallback(tmp_path: Path) -> None:
    """Verify BSD falls back to ~/Downloads when XDG config is missing."""
    mock_home = tmp_path / "home_user"
    mock_home.mkdir()
    expected_downloads = mock_home / "Downloads"

    with patch("platform.system", return_value="OpenBSD"), patch.dict(
        os.environ,
        {
            "XDG_CONFIG_HOME": str(mock_home / "nonexistent"),
            "HOME": str(mock_home),
            "USERPROFILE": str(mock_home),
        },
    ), patch.object(Path, "home", return_value=mock_home):
        resolved = directories.get_downloads_dir()
        assert resolved == expected_downloads.resolve()
        assert resolved.exists()


# =============================================================================
# TESTS — BROWSER PROFILE DISCOVERY ON BSD
# =============================================================================


def test_bsd_find_profile_firefox(tmp_path: Path) -> None:
    """Verify Firefox profile discovery under simulated BSD."""
    mock_home = tmp_path / "user"
    ff_dir = mock_home / ".mozilla" / "firefox"
    ff_dir.mkdir(parents=True)
    (ff_dir / "profiles.ini").write_text("[Profile0]\nName=default\n")

    with patch.dict(
        os.environ,
        {"HOME": str(mock_home), "USERPROFILE": str(mock_home)},
    ):
        profiles = profile.find_profile("Firefox", "FreeBSD")
        assert len(profiles) >= 1
        assert any(".mozilla" in p for p in profiles)


def test_bsd_find_profile_chromium(tmp_path: Path) -> None:
    """Verify Chromium profile discovery on OpenBSD using ~/.config."""
    mock_home = tmp_path / "user"
    chrom_dir = mock_home / ".config" / "chromium"
    chrom_dir.mkdir(parents=True)
    (chrom_dir / "Local State").write_text("{}")

    with patch.dict(
        os.environ,
        {"HOME": str(mock_home), "USERPROFILE": str(mock_home)},
    ):
        profiles = profile.find_profile("Chromium", "OpenBSD")
        assert len(profiles) >= 1
        assert any("chromium" in p for p in profiles)


# =============================================================================
# TESTS — PERMISSIONS ON BSD
# =============================================================================


def test_bsd_is_elevated_root() -> None:
    """Verify is_elevated returns True when geteuid is 0 on BSD."""
    with patch("os.geteuid", return_value=0, create=True), patch(
        "platform.system", return_value="FreeBSD"
    ):
        assert permissions.is_elevated() is True


def test_bsd_is_elevated_standard_user() -> None:
    """Verify is_elevated returns False for regular user UIDs on BSD."""
    with patch("os.geteuid", return_value=1001, create=True), patch(
        "platform.system", return_value="FreeBSD"
    ):
        assert permissions.is_elevated() is False


# =============================================================================
# TESTS — QT COMPATIBILITY ON BSD
# =============================================================================


def test_bsd_qt_backend_defaults_to_xcb() -> None:
    """Verify QT_QPA_PLATFORM is automatically set to xcb on BSD."""
    with patch("sys.platform", "freebsd14"), patch.dict(
        os.environ, {}, clear=True
    ):
        qt._configure_linux_environment()
        assert os.environ.get("QT_QPA_PLATFORM") == "xcb"


def test_bsd_qt_backend_preserves_user_override() -> None:
    """Verify user-specified QT_QPA_PLATFORM is not overwritten on BSD."""
    with patch("sys.platform", "freebsd14"), patch.dict(
        os.environ, {"QT_QPA_PLATFORM": "wayland"}, clear=True
    ):
        qt._configure_linux_environment()
        assert os.environ.get("QT_QPA_PLATFORM") == "wayland"


def test_bsd_qt_backend_defaults_to_xcb_with_xwayland() -> None:
    """Verify non-Linux POSIX desktops keep xcb when XWayland exists."""
    env = {"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}
    with patch("sys.platform", "freebsd14"), patch.dict(
        os.environ, env, clear=True
    ):
        qt._configure_linux_environment()
        assert os.environ.get("QT_QPA_PLATFORM") == "xcb"


def test_linux_qt_backend_uses_xcb_on_x11() -> None:
    """Verify X11-only Linux sessions default to xcb."""
    with patch("sys.platform", "linux"), patch.dict(
        os.environ, {"DISPLAY": ":0"}, clear=True
    ):
        qt._configure_linux_environment()
        assert os.environ.get("QT_QPA_PLATFORM") == "xcb"


def test_linux_qt_backend_allows_pure_wayland() -> None:
    """Verify pure Wayland sessions without DISPLAY avoid forcing xcb."""
    with patch("sys.platform", "linux"), patch.dict(
        os.environ, {"WAYLAND_DISPLAY": "wayland-0"}, clear=True
    ):
        qt._configure_linux_environment()
        assert os.environ.get("QT_QPA_PLATFORM") is None


def test_linux_flatpak_kde_uses_wayland_and_kde_theme() -> None:
    """Verify Flatpak KDE sets kde platformtheme and avoids xcb crash."""
    env = {
        "FLATPAK_ID": "io.github.junimobyte.Atlas",
        "WAYLAND_DISPLAY": "wayland-0",
        "XDG_CURRENT_DESKTOP": "KDE",
    }
    with patch("sys.platform", "linux"), patch.dict(
        os.environ, env, clear=True
    ):
        qt._configure_linux_environment()
        assert os.environ.get("QT_QPA_PLATFORM") is None
        assert os.environ.get("QT_QPA_PLATFORMTHEME") == "kde"


def test_linux_flatpak_preserves_explicit_platformtheme() -> None:
    """Verify explicit QT_QPA_PLATFORMTHEME is preserved inside Flatpak."""
    env = {
        "FLATPAK_ID": "io.github.junimobyte.Atlas",
        "WAYLAND_DISPLAY": "wayland-0",
        "DISPLAY": ":0",
        "XDG_CURRENT_DESKTOP": "KDE",
        "QT_QPA_PLATFORMTHEME": "qt6ct",
    }
    with patch("sys.platform", "linux"), patch.dict(
        os.environ, env, clear=True
    ):
        qt._configure_linux_environment()
        assert os.environ.get("QT_QPA_PLATFORM") is None
        assert os.environ.get("QT_QPA_PLATFORMTHEME") == "qt6ct"


def test_linux_flatpak_non_kde_leaves_platformtheme_unset() -> None:
    """Verify Flatpak on non-KDE desktops leaves platformtheme unset."""
    env = {
        "FLATPAK_ID": "io.github.junimobyte.Atlas",
        "WAYLAND_DISPLAY": "wayland-0",
        "DISPLAY": ":0",
        "XDG_CURRENT_DESKTOP": "GNOME",
    }
    with patch("sys.platform", "linux"), patch.dict(
        os.environ, env, clear=True
    ):
        qt._configure_linux_environment()
        assert os.environ.get("QT_QPA_PLATFORM") is None
        assert os.environ.get("QT_QPA_PLATFORMTHEME") is None


def test_linux_qt_backend_keeps_xcb_for_tiling_wm() -> None:
    """Verify tiling WMs with XWayland preserve the xcb default."""
    env = {
        "WAYLAND_DISPLAY": "wayland-0",
        "DISPLAY": ":0",
        "XDG_CURRENT_DESKTOP": "Hyprland",
    }
    with patch("sys.platform", "linux"), patch(
        "atlas.lib.system.read_os_release",
        return_value={"ID": "arch"},
    ), patch.dict(os.environ, env, clear=True):
        qt._configure_linux_environment()
        assert os.environ.get("QT_QPA_PLATFORM") == "xcb"


@pytest.mark.parametrize(
    "os_release",
    [
        {"ID": "ubuntu", "VERSION_ID": "20.04"},
        {"ID": "ubuntu", "VERSION_ID": "22.04"},
        {"ID": "linuxmint", "UBUNTU_CODENAME": "jammy", "VERSION_ID": "21.3"},
        {"ID": "debian", "VERSION_ID": "12"},
        {"ID": "fedora", "VERSION_ID": "39"},
    ],
)
def test_linux_qt_backend_keeps_xcb_on_legacy_distros(
    os_release: dict,
) -> None:
    """Verify older Linux distros keep xcb on XWayland sessions."""
    env = {
        "WAYLAND_DISPLAY": "wayland-0",
        "DISPLAY": ":0",
        "XDG_CURRENT_DESKTOP": "ubuntu:GNOME",
    }
    with patch("sys.platform", "linux"), patch(
        "atlas.lib.system.read_os_release", return_value=os_release
    ), patch.dict(os.environ, env, clear=True):
        qt._configure_linux_environment()
        assert os.environ.get("QT_QPA_PLATFORM") == "xcb"


@pytest.mark.parametrize(
    "os_release",
    [
        {"ID": "cachyos"},
        {"ID": "ubuntu", "VERSION_ID": "24.04"},
        {"ID": "ubuntu", "VERSION_ID": "26.04"},
        {"ID": "debian", "VERSION_ID": "13"},
        {"ID": "fedora", "VERSION_ID": "41"},
    ],
)
def test_linux_qt_backend_allows_wayland_on_modern_distros(
    os_release: dict,
) -> None:
    """Verify modern non-tiling Wayland distros do not force xcb."""
    env = {
        "WAYLAND_DISPLAY": "wayland-0",
        "DISPLAY": ":0",
        "XDG_CURRENT_DESKTOP": "KDE",
    }
    with patch("sys.platform", "linux"), patch(
        "atlas.lib.system.read_os_release", return_value=os_release
    ), patch.dict(os.environ, env, clear=True):
        qt._configure_linux_environment()
        assert os.environ.get("QT_QPA_PLATFORM") is None


def test_linux_frozen_binary_uses_xcb_and_gdk_x11_on_wayland() -> None:
    """Verify frozen Ubuntu 20.04 builds force xcb and GDK_BACKEND=x11."""
    env = {
        "WAYLAND_DISPLAY": "wayland-0",
        "DISPLAY": ":0",
        "XDG_CURRENT_DESKTOP": "ubuntu:GNOME",
    }
    with patch("sys.platform", "linux"), patch.object(
        qt.sys, "frozen", True, create=True
    ), patch(
        "atlas.lib.system.read_os_release",
        return_value={"ID": "ubuntu", "VERSION_ID": "26.04"},
    ), patch.dict(os.environ, env, clear=True):
        qt._configure_frozen_linux_environment()
        qt._configure_linux_environment()
        assert os.environ.get("QT_QPA_PLATFORM") == "xcb"
        assert os.environ.get("GDK_BACKEND") == "x11"


def test_linux_frozen_isolates_external_plugins_and_gtk_modules(
    tmp_path: Path,
) -> None:
    """Verify frozen builds strip host Qt plugins and GTK modules safely."""
    bundled = str(tmp_path / "meipass" / "plugins")
    meipass = str(tmp_path / "meipass")
    external_qt = str(tmp_path / "host_qt")
    orig_plugins = os.pathsep.join([bundled, external_qt])
    env = {
        "DISPLAY": ":0",
        "QT_PLUGIN_PATH": orig_plugins,
        "QT_QPA_PLATFORM_PLUGIN_PATH": external_qt,
        "GTK_MODULES": "appmenu-gtk-module",
        "GTK3_MODULES": "colorreload-gtk-module",
    }
    with patch("sys.platform", "linux"), patch.object(
        qt.sys, "frozen", True, create=True
    ), patch.object(qt.sys, "_MEIPASS", meipass, create=True), patch.dict(
        os.environ, env, clear=True
    ):
        qt._configure_frozen_linux_environment()
        assert os.environ.get("QT_PLUGIN_PATH") == bundled
        assert os.environ.get("QT_PLUGIN_PATH_ORIG") == orig_plugins
        assert "QT_QPA_PLATFORM_PLUGIN_PATH" not in os.environ
        assert os.environ.get("QT_QPA_PLATFORM_PLUGIN_PATH_ORIG") == (
            external_qt
        )
        assert "GTK_MODULES" not in os.environ
        assert os.environ.get("GTK_MODULES_ORIG") == "appmenu-gtk-module"
        assert "GTK3_MODULES" not in os.environ
        assert os.environ.get("GTK3_MODULES_ORIG") == (
            "colorreload-gtk-module"
        )
        clean = integration._get_clean_desktop_environment()
        assert clean["QT_PLUGIN_PATH"] == orig_plugins
        assert clean["GTK_MODULES"] == "appmenu-gtk-module"
        assert clean["GTK3_MODULES"] == "colorreload-gtk-module"


def test_linux_frozen_pure_wayland_preserves_backend() -> None:
    """Verify frozen builds avoid xcb/GDK x11 when DISPLAY is unset."""
    env = {
        "WAYLAND_DISPLAY": "wayland-0",
        "XDG_CURRENT_DESKTOP": "GNOME",
    }
    with patch("sys.platform", "linux"), patch.object(
        qt.sys, "frozen", True, create=True
    ), patch.dict(os.environ, env, clear=True):
        qt._configure_frozen_linux_environment()
        qt._configure_linux_environment()
        assert os.environ.get("QT_QPA_PLATFORM") is None
        assert os.environ.get("GDK_BACKEND") is None


def test_read_os_release_parses_and_handles_missing(tmp_path: Path) -> None:
    """Verify os-release parser handles quoted entries and missing paths."""
    release_file = tmp_path / "os-release"
    release_file.write_text(
        '# comment\nID=ubuntu\nVERSION_ID="22.04"\nUBUNTU_CODENAME=jammy\n',
        encoding="utf-8",
    )
    assert system.read_os_release(str(release_file)) == {
        "ID": "ubuntu",
        "VERSION_ID": "22.04",
        "UBUNTU_CODENAME": "jammy",
    }
    assert system.read_os_release(str(tmp_path / "missing")) == {}


# =============================================================================
# TESTS — DESKTOP INTEGRATION ON BSD
# =============================================================================


def test_bsd_open_folder_platform_dispatches_posix(tmp_path: Path) -> None:
    """Verify open_folder on BSD uses POSIX opener dispatch."""
    target = tmp_path / "output"
    target.mkdir()

    mock_run = MagicMock(return_value=True)
    with patch("platform.system", return_value="FreeBSD"), patch(
        "atlas.lib.integration._run_linux_open", mock_run
    ), patch("threading.Thread") as mock_thread:
        integration._open_folder_platform(target)
        assert mock_thread.called
        target_fn = mock_thread.call_args[1]["target"]
        target_fn()
        mock_run.assert_called_once_with(target)


def test_bsd_tiling_wm_detection() -> None:
    """Verify tiling window manager detection on BSD via SWAYSOCK."""
    with patch("sys.platform", "freebsd14"), patch.dict(
        os.environ, {"SWAYSOCK": "/tmp/sway-ipc.sock"}
    ):
        assert integration._is_tiling_window_manager() is True
