"""Atlas | Tests | Packages | Integration.

Unit tests for integration.py OS folder helpers.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import subprocess
import sys
import threading
from pathlib import Path
from typing import List, Optional
from unittest.mock import MagicMock, patch

import pytest

from atlas.backup import archive as Archive  # noqa: N812
from atlas.lib import integration

# =============================================================================
# FIXTURES
# =============================================================================


@pytest.fixture
def temp_folder(tmp_path: Path) -> Path:
    """Create a temporary folder for testing."""
    folder = tmp_path / "test_folder"
    folder.mkdir()
    return folder


@pytest.fixture
def missing_folder(tmp_path: Path) -> Path:
    """Provide a folder path that does not exist."""
    return tmp_path / "missing_folder"


@pytest.fixture
def mock_warning(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Mock show_warning to verify warning messages."""
    mock = MagicMock()
    monkeypatch.setattr("atlas.lib.integration.show_warning", mock)
    return mock


# =============================================================================
# TESTS — open_folder
# =============================================================================


def test_open_folder_with_valid_path(temp_folder: Path) -> None:
    """Verify that valid folders are opened without errors."""
    with patch("atlas.lib.integration._open_folder_platform") as mock_open:
        integration.open_folder(temp_folder)
        mock_open.assert_called_once_with(temp_folder)


def test_open_folder_none_uses_zip_output_dir(
    tmp_path: Path,
) -> None:
    """Verify fallback to ZIP_OUTPUT_DIR from a prior run."""
    fake_dir = tmp_path / "archive_dir"
    fake_dir.mkdir()
    with patch.object(Archive, "ZIP_OUTPUT_DIR", fake_dir):
        with patch("atlas.lib.integration._open_folder_platform") as mock_open:
            integration.open_folder(None)
            mock_open.assert_called_once_with(fake_dir)


def test_open_folder_none_uses_default_output_dir(
    tmp_path: Path,
) -> None:
    """Verify fallback to _get_default_output_dir."""
    fake_dir = tmp_path / "default_dir"
    fake_dir.mkdir()
    with patch.object(Archive, "ZIP_OUTPUT_DIR", None):
        with patch.object(
            Archive, "_get_default_output_dir", return_value=fake_dir
        ):
            with patch(
                "atlas.lib.integration._open_folder_platform"
            ) as mock_open:
                integration.open_folder(None)
                mock_open.assert_called_once_with(fake_dir)


def test_open_folder_none_and_archive_none(
    mock_warning: MagicMock,
) -> None:
    """Verify warning is shown if no path resolves."""
    missing = Path("/tmp/_atlas_nonexistent_12345")
    with patch.object(Archive, "ZIP_OUTPUT_DIR", None):
        with patch.object(
            Archive, "_get_default_output_dir", return_value=missing
        ):
            integration.open_folder(None)
            mock_warning.assert_called_once()
            args = mock_warning.call_args[1]
            assert "Folder Not Found" in args["message"]


def test_open_folder_missing_folder(
    missing_folder: Path, mock_warning: MagicMock
) -> None:
    """Verify that a warning is shown for nonexistent folders."""
    integration.open_folder(missing_folder)
    mock_warning.assert_called_once()
    args = mock_warning.call_args[1]
    assert "Folder Not Found" in args["message"]


@pytest.mark.parametrize(
    "system_name, expected_call",
    [
        ("windows", "os.startfile"),
        ("darwin", "subprocess.call"),
        ("linux", "subprocess.Popen"),
    ],
)
def test_open_folder_platform_calls(
    temp_folder: Path,
    system_name: str,
    expected_call: str,
) -> None:
    """Verify the correct OS-specific opening function is called."""
    folder = temp_folder
    with patch("platform.system", return_value=system_name):
        if expected_call == "os.startfile":
            with patch("os.startfile", create=True) as mock_start:
                integration._open_folder_platform(folder)
                mock_start.assert_called_once_with(folder)
        elif expected_call == "subprocess.call":
            with patch("subprocess.call") as mock_sub:
                integration._open_folder_platform(folder)
                mock_sub.assert_called_once()
                assert str(folder) in mock_sub.call_args[0][0]
        else:  # subprocess.Popen via threading
            mock_proc = MagicMock()
            mock_proc.wait.return_value = 0
            with patch("subprocess.Popen", return_value=mock_proc) as mock_p:
                with patch("threading.Thread") as mock_thread_class:
                    mock_thread_instance = MagicMock()
                    mock_thread_class.return_value = mock_thread_instance

                    integration._open_folder_platform(folder)

                    mock_thread_class.assert_called_once()
                    mock_thread_instance.start.assert_called_once()

                    target = mock_thread_class.call_args[1].get("target")
                    if target:
                        target()

                    mock_p.assert_called_once()
                    assert str(folder) in mock_p.call_args[0][0]
                    kwargs = mock_p.call_args[1]
                    assert kwargs["stdin"] == subprocess.DEVNULL
                    assert kwargs["stdout"] == subprocess.DEVNULL
                    assert kwargs["stderr"] == subprocess.DEVNULL
                    assert kwargs["start_new_session"] is True


def test_open_folder_handles_exception(
    temp_folder: Path, mock_warning: MagicMock
) -> None:
    """Verify exception handling during folder opening."""
    with patch(
        "atlas.lib.integration._open_folder_platform",
        side_effect=Exception("Boom"),
    ):
        integration.open_folder(temp_folder)
        mock_warning.assert_called_once()
        args = mock_warning.call_args[1]
        assert "Failed to Open Folder" in args["message"]


# =============================================================================
# TESTS — Linux Desktop Environment and Candidate Handlers
# =============================================================================


def test_get_clean_desktop_environment_restores_ld_library_path_orig(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify LD_LIBRARY_PATH_ORIG is restored to LD_LIBRARY_PATH."""
    monkeypatch.setenv("LD_LIBRARY_PATH", "/tmp/_MEI12345")
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", "/usr/lib:/usr/local/lib")
    clean = integration._get_clean_desktop_environment()
    assert clean["LD_LIBRARY_PATH"] == "/usr/lib:/usr/local/lib"
    assert "LD_LIBRARY_PATH_ORIG" not in clean


def test_get_clean_desktop_environment_removes_qt_and_gio_overrides(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify Qt, GIO, and AT bridge overrides are removed."""
    monkeypatch.setenv("LD_LIBRARY_PATH", "/tmp/_MEI12345")
    monkeypatch.delenv("LD_LIBRARY_PATH_ORIG", raising=False)
    monkeypatch.setenv("QT_PLUGIN_PATH", "/tmp/_MEI12345/plugins")
    monkeypatch.setenv(
        "QT_QPA_PLATFORM_PLUGIN_PATH", "/tmp/_MEI12345/platforms"
    )
    monkeypatch.setenv("QT_QPA_PLATFORM", "xcb")
    monkeypatch.setenv("QT_STYLE_OVERRIDE", "fusion")
    monkeypatch.setenv("QML_IMPORT_PATH", "/tmp/_MEI12345/qml")
    monkeypatch.setenv("QML2_IMPORT_PATH", "/tmp/_MEI12345/qml")
    monkeypatch.setenv("GIO_MODULE_DIR", "")
    monkeypatch.setenv("NO_AT_BRIDGE", "1")

    clean = integration._get_clean_desktop_environment()
    assert "LD_LIBRARY_PATH" not in clean
    assert "QT_PLUGIN_PATH" not in clean
    assert "QT_QPA_PLATFORM_PLUGIN_PATH" not in clean
    assert "QT_QPA_PLATFORM" not in clean
    assert "QT_STYLE_OVERRIDE" not in clean
    assert "QML_IMPORT_PATH" not in clean
    assert "QML2_IMPORT_PATH" not in clean
    assert "GIO_MODULE_DIR" not in clean
    assert "NO_AT_BRIDGE" not in clean


def test_get_clean_desktop_environment_frozen_removes_python_overrides(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify frozen Python variables are stripped when frozen."""
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setenv("PYTHONPATH", "/tmp/_MEI12345")
    monkeypatch.setenv("PYTHONHOME", "/tmp/_MEI12345")
    monkeypatch.setenv("_MEIPASS2", "/tmp/_MEI12345")

    clean = integration._get_clean_desktop_environment()
    assert "PYTHONPATH" not in clean
    assert "PYTHONHOME" not in clean
    assert "_MEIPASS2" not in clean


def test_get_clean_desktop_environment_restores_orig_and_preserves_host(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Restore *_ORIG overrides while keeping host DE/NixOS paths intact."""
    monkeypatch.setenv("XDG_DATA_DIRS", "/tmp/bundle/share:/usr/share")
    monkeypatch.setenv("XDG_DATA_DIRS_ORIG", "/nix/store/share:/usr/share")
    monkeypatch.setenv("QT_QPA_PLATFORMTHEME", "kde")
    monkeypatch.setenv("GTK_PATH", "/tmp/bad_gtk")
    monkeypatch.setenv("GTK_PATH_ORIG", "/nix/store/gtk")
    monkeypatch.setenv("QT_PLUGIN_PATH", "/tmp/bad_qt")
    monkeypatch.setenv("QT_PLUGIN_PATH_ORIG", "/nix/store/qt/plugins")
    monkeypatch.setenv("GI_TYPELIB_PATH", "/nix/store/girepository")

    clean = integration._get_clean_desktop_environment()
    assert clean["XDG_DATA_DIRS"] == "/nix/store/share:/usr/share"
    assert "XDG_DATA_DIRS_ORIG" not in clean
    assert clean["QT_QPA_PLATFORMTHEME"] == "kde"
    assert clean["GTK_PATH"] == "/nix/store/gtk"
    assert "GTK_PATH_ORIG" not in clean
    assert clean["QT_PLUGIN_PATH"] == "/nix/store/qt/plugins"
    assert "QT_PLUGIN_PATH_ORIG" not in clean
    assert clean["GI_TYPELIB_PATH"] == "/nix/store/girepository"


def test_is_kde_true(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify _is_kde returns True for KDE sessions."""
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    monkeypatch.delenv("KDE_SESSION_VERSION", raising=False)
    assert integration._is_kde() is True

    monkeypatch.delenv("XDG_CURRENT_DESKTOP", raising=False)
    monkeypatch.setenv("KDE_SESSION_VERSION", "6")
    assert integration._is_kde() is True


def test_is_kde_false(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify _is_kde returns False for non-KDE sessions."""
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    monkeypatch.delenv("KDE_SESSION_VERSION", raising=False)
    monkeypatch.delenv("DESKTOP_SESSION", raising=False)
    monkeypatch.delenv("XDG_SESSION_DESKTOP", raising=False)
    assert integration._is_kde() is False


def test_get_linux_file_manager_candidates_kde(
    temp_folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify KDE candidates prioritize dispatchers ahead of binaries."""
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    monkeypatch.delenv("KDE_SESSION_VERSION", raising=False)
    candidates = integration._get_linux_file_manager_candidates(temp_folder)
    exes = [cmd[0] for cmd in candidates]
    assert exes[0] == "xdg-open"
    assert "dolphin" in exes
    assert "kde-open6" in exes
    assert "kioclient6" in exes
    assert exes.index("kde-open6") < exes.index("dolphin")
    assert exes.index("kioclient6") < exes.index("dolphin")


def test_get_linux_file_manager_candidates_non_kde(
    temp_folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify generic candidates for non-KDE environments."""
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    monkeypatch.delenv("KDE_SESSION_VERSION", raising=False)
    candidates = integration._get_linux_file_manager_candidates(temp_folder)
    exes = [cmd[0] for cmd in candidates]
    assert exes[0] == "xdg-open"
    assert "nautilus" in exes
    assert "gio" in exes
    assert "exo-open" in exes


def test_run_linux_open_kde_fallback(
    temp_folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify fallback to dolphin when xdg-open fails on KDE Plasma."""
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")

    def fake_which(
        cmd: str, path: Optional[str] = None
    ) -> Optional[str]:
        if cmd == "dolphin":
            return "/usr/bin/dolphin"
        return None

    monkeypatch.setattr("shutil.which", fake_which)
    monkeypatch.setattr(integration, "DIRECT_LAUNCH_GRACE_SECONDS", 0.0)

    calls = []

    def fake_popen(cmd: List[str], **kwargs: object) -> MagicMock:
        calls.append(cmd)
        proc = MagicMock()
        if cmd[0] == "xdg-open":
            proc.wait.return_value = 2
        elif cmd[0] == "dolphin":
            proc.poll.return_value = 0
        else:
            proc.wait.return_value = 1
            proc.poll.return_value = 1
        return proc

    monkeypatch.setattr("subprocess.Popen", fake_popen)

    result = integration._run_linux_open(temp_folder)
    assert result is True
    assert len(calls) == 2
    assert calls[0][0] == "xdg-open"
    assert calls[1][0] == "dolphin"


def test_run_linux_open_all_fail(
    temp_folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify _run_linux_open returns False when all candidates fail."""
    monkeypatch.setattr("shutil.which", lambda *args, **kwargs: None)
    fail_proc = MagicMock()
    fail_proc.wait.return_value = 1
    fail_proc.poll.return_value = 1
    monkeypatch.setattr("subprocess.Popen", lambda *args, **kwargs: fail_proc)

    result = integration._run_linux_open(temp_folder)
    assert result is False


def test_is_tiling_window_manager_swaysock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify True when SWAYSOCK is present on Linux."""
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("SWAYSOCK", "/run/user/1000/sway-ipc.sock")
    assert integration._is_tiling_window_manager() is True


def test_is_tiling_window_manager_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify True when session desktop names a tiling WM."""
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.delenv("SWAYSOCK", raising=False)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "i3")
    assert integration._is_tiling_window_manager() is True


def test_is_tiling_window_manager_false(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify False on floating desktops like GNOME or KDE."""
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.delenv("SWAYSOCK", raising=False)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    monkeypatch.delenv("XDG_SESSION_DESKTOP", raising=False)
    monkeypatch.delenv("DESKTOP_SESSION", raising=False)
    assert integration._is_tiling_window_manager() is False


def test_is_tiling_window_manager_non_linux(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify False on non-Linux platforms."""
    monkeypatch.setattr(sys, "platform", "win32")
    assert integration._is_tiling_window_manager() is False


def test_run_linux_open_timeout_fallback(
    temp_folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify timeout on xdg-open falls back to next candidate."""
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")

    def fake_which(
        cmd: str, path: Optional[str] = None
    ) -> Optional[str]:
        if cmd == "dolphin":
            return "/usr/bin/dolphin"
        return None

    monkeypatch.setattr("shutil.which", fake_which)
    monkeypatch.setattr(integration, "DIRECT_LAUNCH_GRACE_SECONDS", 0.0)

    calls = []
    xdg_proc = MagicMock()
    xdg_proc.wait.side_effect = [
        subprocess.TimeoutExpired(cmd=["xdg-open"], timeout=3),
        0,
    ]
    dolphin_proc = MagicMock()
    dolphin_proc.poll.return_value = 0

    def fake_popen(cmd: List[str], **kwargs: object) -> MagicMock:
        calls.append(cmd)
        if cmd[0] == "xdg-open":
            return xdg_proc
        return dolphin_proc

    monkeypatch.setattr("subprocess.Popen", fake_popen)

    result = integration._run_linux_open(temp_folder)
    assert result is True
    assert len(calls) == 2
    assert calls[0][0] == "xdg-open"
    assert calls[1][0] == "dolphin"
    xdg_proc.terminate.assert_called_once()


def test_run_linux_open_keeps_foreground_file_manager_alive(
    temp_folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Foreground file managers stay open and are reaped asynchronously."""
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "Sway")

    monkeypatch.setattr(
        "shutil.which",
        lambda cmd, path=None: (
            "/usr/bin/pcmanfm" if cmd == "pcmanfm" else None
        ),
    )
    monkeypatch.setattr(integration, "DIRECT_LAUNCH_GRACE_SECONDS", 0.01)
    monkeypatch.setattr(integration, "_DIRECT_POLL_INTERVAL", 0.005)

    xdg_proc = MagicMock()
    xdg_proc.wait.return_value = 1

    fm_proc = MagicMock()
    fm_proc.poll.return_value = None

    def fake_popen(cmd: List[str], **kwargs: object) -> MagicMock:
        return xdg_proc if cmd[0] == "xdg-open" else fm_proc

    reaper_threads = []
    mock_thread_instance = MagicMock()

    def fake_thread(*args: object, **kwargs: object) -> MagicMock:
        reaper_threads.append(kwargs)
        return mock_thread_instance

    monkeypatch.setattr("subprocess.Popen", fake_popen)
    monkeypatch.setattr("threading.Thread", fake_thread)

    result = integration._run_linux_open(temp_folder)
    assert result is True
    fm_proc.terminate.assert_not_called()
    fm_proc.kill.assert_not_called()
    assert len(reaper_threads) == 1
    assert reaper_threads[0]["target"] is integration._reap_process
    assert reaper_threads[0]["args"] == (fm_proc,)
    assert reaper_threads[0]["daemon"] is True
    mock_thread_instance.start.assert_called_once()


def test_run_linux_open_foreground_crash_falls_back(
    temp_folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Immediate non-zero exit in a GUI opener advances to next candidate."""
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "XFCE")

    def fake_which(
        cmd: str, path: Optional[str] = None
    ) -> Optional[str]:
        if cmd in ("dolphin", "thunar"):
            return f"/usr/bin/{cmd}"
        return None

    monkeypatch.setattr("shutil.which", fake_which)
    monkeypatch.setattr(integration, "DIRECT_LAUNCH_GRACE_SECONDS", 0.01)
    monkeypatch.setattr(integration, "_DIRECT_POLL_INTERVAL", 0.005)

    calls = []

    def fake_popen(cmd: List[str], **kwargs: object) -> MagicMock:
        calls.append(cmd[0])
        proc = MagicMock()
        if cmd[0] == "xdg-open":
            proc.wait.return_value = 3
        elif cmd[0] == "dolphin":
            proc.poll.return_value = 1
        elif cmd[0] == "thunar":
            proc.poll.return_value = None
        return proc

    monkeypatch.setattr("subprocess.Popen", fake_popen)
    with patch("threading.Thread") as mock_thread:
        result = integration._run_linux_open(temp_folder)

    assert result is True
    assert calls == ["xdg-open", "dolphin", "thunar"]
    mock_thread.assert_called_once()


def test_build_terminal_command() -> None:
    """Verify terminal command generation for various emulators."""
    assert integration._build_terminal_command(
        "foot", "ranger", "/path"
    ) == ["foot", "ranger", "/path"]
    assert integration._build_terminal_command(
        "wezterm", "ranger", "/path"
    ) == ["wezterm", "start", "--", "ranger", "/path"]
    assert integration._build_terminal_command(
        "gnome-terminal", "ranger", "/path"
    ) == ["gnome-terminal", "--", "ranger", "/path"]
    assert integration._build_terminal_command(
        "alacritty", "ranger", "/path"
    ) == ["alacritty", "-e", "ranger", "/path"]
    assert integration._build_terminal_command(
        "ghostty", "ranger", "/path"
    ) == ["ghostty", "-e", "ranger", "/path"]
    assert integration._build_terminal_command(
        "xfce4-terminal", "ranger", "/path with spaces"
    ) == ["xfce4-terminal", "-e", "ranger '/path with spaces'"]


def test_get_terminal_file_manager_candidates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify terminal FM candidates returned when tools exist."""
    def fake_which(
        cmd: str, path: Optional[str] = None
    ) -> Optional[str]:
        if cmd in ("foot", "ranger"):
            return f"/usr/bin/{cmd}"
        return None

    monkeypatch.setattr("shutil.which", fake_which)
    candidates = integration._get_terminal_file_manager_candidates(
        "/test/path", env={"PATH": "/usr/bin"}
    )
    assert len(candidates) >= 1
    assert candidates[0] == ["foot", "ranger", "/test/path"]


def test_get_terminal_candidates_skips_foot_on_x11_and_uses_xdg_terminal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Skip Wayland-only foot on X11, honor xdg-terminal-exec and $TERMINAL."""
    available = {"xdg-terminal-exec", "st", "foot", "alacritty", "xterm", "mc"}

    def fake_which(
        cmd: str, path: Optional[str] = None
    ) -> Optional[str]:
        return f"/usr/bin/{cmd}" if cmd in available else None

    monkeypatch.setattr("shutil.which", fake_which)
    candidates = integration._get_terminal_file_manager_candidates(
        "/test/path",
        env={"PATH": "/usr/bin", "DISPLAY": ":0", "TERMINAL": "st"},
    )
    assert candidates == [
        ["xdg-terminal-exec", "mc", "/test/path"],
        ["st", "-e", "mc", "/test/path"],
        ["alacritty", "-e", "mc", "/test/path"],
        ["xterm", "-e", "mc", "/test/path"],
    ]

    # When $TERMINAL itself points to xdg-terminal-exec, do not emit -e twice.
    dup_candidates = integration._get_terminal_file_manager_candidates(
        "/test/path",
        env={
            "PATH": "/usr/bin",
            "DISPLAY": ":0",
            "TERMINAL": "xdg-terminal-exec",
        },
    )
    assert ["xdg-terminal-exec", "-e", "mc", "/test/path"] not in (
        dup_candidates
    )


def test_dispatch_open_folder_warning(
    temp_folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify _dispatch_open_folder_warning invokes warning dialog."""
    from atlas.compatibility.qt import QtWidgets

    mock_failed = MagicMock()
    monkeypatch.setattr(
        "atlas.lib.integration._show_open_folder_failed", mock_failed
    )
    integration._dispatch_open_folder_warning(temp_folder)
    app = QtWidgets.QApplication.instance()
    if app:
        app.processEvents()
    mock_failed.assert_called_once_with(temp_folder)


def test_dispatch_open_folder_warning_from_daemon_thread(
    temp_folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify daemon failures are queued to the existing Qt UI thread."""
    from atlas.compatibility.qt import QtWidgets

    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication(sys.argv[:1])

    mock_failed = MagicMock()
    monkeypatch.setattr(
        "atlas.lib.integration._show_open_folder_failed", mock_failed
    )
    monkeypatch.setattr(
        integration, "_OPEN_FOLDER_WARNING_DISPATCHER", None
    )
    assert integration._get_open_folder_warning_dispatcher() is not None

    worker = threading.Thread(
        target=integration._dispatch_open_folder_warning,
        args=(temp_folder,),
        daemon=True,
    )
    worker.start()
    worker.join()
    app.processEvents()

    mock_failed.assert_called_once_with(temp_folder)


# =============================================================================
# TEST EXECUTION
# =============================================================================

if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
