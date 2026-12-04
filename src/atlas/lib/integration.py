"""Atlas | Packages | Integration.

User-facing operating system integration helpers for Atlas.

Provides safe, cross-platform access to desktop features such as
opening folders in the system file manager.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import logging
import os
import platform
import shlex
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional, Set

from atlas.backup import archive as Archive  # noqa: N812
from atlas.compatibility.qt import QtCore, QtWidgets
from atlas.display.popup import show_warning

# =============================================================================
# LOGGING
# =============================================================================

LOGGER = logging.getLogger(__name__)


def _queued_connection_type() -> object:
    """Return the Qt queued-connection enum for either supported binding."""
    connection_type = getattr(QtCore.Qt, "ConnectionType", QtCore.Qt)
    return connection_type.QueuedConnection


class _OpenFolderWarningDispatcher(QtCore.QObject):
    """Relay folder-open failures from background work to the Qt UI thread."""

    warning_requested = QtCore.pyqtSignal(object)

    def __init__(self, parent: QtCore.QObject) -> None:
        """Initialize the dispatcher in the application's UI thread."""
        super().__init__(parent)
        self.warning_requested.connect(
            self._show_warning, _queued_connection_type()
        )

    @QtCore.pyqtSlot(object)
    def _show_warning(self, folder_path: object) -> None:
        """Show the warning after Qt has returned to its UI event loop."""
        if isinstance(folder_path, Path):
            _show_open_folder_failed(folder_path)


_OPEN_FOLDER_WARNING_DISPATCHER: Optional[_OpenFolderWarningDispatcher] = None


def _get_open_folder_warning_dispatcher(
) -> Optional[_OpenFolderWarningDispatcher]:
    """Return a dispatcher owned by the application's main Qt thread.

    The Linux opener runs in a daemon thread. A ``QTimer`` made in that
    thread has no event loop, so it cannot reliably deliver a warning. Create
    this QObject before launching the daemon and use its queued signal to
    post failures back to the application thread.
    """
    global _OPEN_FOLDER_WARNING_DISPATCHER

    try:
        app = QtWidgets.QApplication.instance()
        if app is None or QtCore.QThread.currentThread() != app.thread():
            return None

        dispatcher = _OPEN_FOLDER_WARNING_DISPATCHER
        if dispatcher is not None:
            try:
                if dispatcher.parent() is app:
                    return dispatcher
            except RuntimeError:
                # The QApplication was already torn down; recreate lazily.
                pass

        _OPEN_FOLDER_WARNING_DISPATCHER = _OpenFolderWarningDispatcher(app)
        return _OPEN_FOLDER_WARNING_DISPATCHER
    except Exception as exc:
        LOGGER.debug("Could not initialize folder warning dispatcher: %s", exc)
        return None


# =============================================================================
# DESKTOP ENVIRONMENT DETECTION
# =============================================================================

_TILING_WINDOW_MANAGERS: Set[str] = {
    "amethyst", "awesome", "berry", "bspwm", "cage", "dwl", "dwm",
    "exwm", "herbstluftwm", "hyprland", "i3", "leftwm", "lspwm",
    "niri", "notched", "qtile", "ratpoison", "river", "spectrwm",
    "stumpwm", "sway", "wingo", "worm", "xmonad",
}

_LINUX_SESSION_VARIABLES = (
    "XDG_CURRENT_DESKTOP",
    "XDG_SESSION_DESKTOP",
    "DESKTOP_SESSION",
)


def _is_tiling_window_manager() -> bool:
    """Return True if the current Linux session is a known tiling WM."""
    if not sys.platform.startswith(
        ("linux", "freebsd", "openbsd", "netbsd", "dragonfly", "sunos")
    ):
        return False
    if "SWAYSOCK" in os.environ:
        return True
    session = " ".join(
        os.environ.get(v, "").lower() for v in _LINUX_SESSION_VARIABLES
    )
    return any(wm in session for wm in _TILING_WINDOW_MANAGERS)


def _is_kde() -> bool:
    """Return True if the current desktop environment is KDE Plasma."""
    desktop = ":".join(
        os.environ.get(v, "") for v in _LINUX_SESSION_VARIABLES
    ).lower()
    return (
        "kde" in desktop
        or "plasma" in desktop
        or "KDE_SESSION_VERSION" in os.environ
    )


# =============================================================================
# FILE OPENER TIMEOUT & TERMINAL FILE MANAGERS
# =============================================================================

OPENER_TIMEOUT_SECONDS = 3
"""Timeout in seconds for folder dispatchers to avoid D-Bus/portal hangs."""

DIRECT_LAUNCH_GRACE_SECONDS = 0.5
"""Startup check window in seconds before detaching foreground openers."""

_DIRECT_POLL_INTERVAL = 0.05

_DISPATCHER_OPENERS = frozenset(
    {
        "xdg-open",
        "gio",
        "exo-open",
        "kde-open6",
        "kde-open5",
        "kde-open",
        "kioclient6",
        "kioclient5",
    }
)

_SANITIZED_ENV_VARS = (
    "LD_LIBRARY_PATH",
    "QT_PLUGIN_PATH",
    "QT_QPA_PLATFORM_PLUGIN_PATH",
    "QT_QPA_PLATFORM",
    "QT_STYLE_OVERRIDE",
    "QML_IMPORT_PATH",
    "QML2_IMPORT_PATH",
    "GIO_MODULE_DIR",
    "NO_AT_BRIDGE",
)

_OPTIONAL_ORIG_VARS = (
    "XDG_DATA_DIRS",
    "GDK_PIXBUF_MODULE_FILE",
    "GDK_PIXBUF_MODULEDIR",
    "GTK_PATH",
    "GTK_EXE_PREFIX",
    "GTK_IM_MODULE_FILE",
    "GI_TYPELIB_PATH",
    "QT_QPA_PLATFORMTHEME",
)

_TERMINAL_FILE_MANAGERS = ("ranger", "yazi", "nnn", "lf", "mc")

_TERMINAL_EMULATORS = (
    "foot",
    "alacritty",
    "kitty",
    "wezterm",
    "ghostty",
    "x-terminal-emulator",
    "xfce4-terminal",
    "konsole",
    "gnome-terminal",
    "xterm",
    "urxvt",
)


def _build_terminal_command(term: str, fm: str, path: str) -> List[str]:
    """Build command to run a terminal file manager inside an emulator."""
    if term in ("foot", "kitty"):
        return [term, fm, path]
    if term == "wezterm":
        return ["wezterm", "start", "--", fm, path]
    if term == "xfce4-terminal":
        return [term, "-e", f"{fm} {shlex.quote(path)}"]
    if term == "gnome-terminal":
        return ["gnome-terminal", "--", fm, path]
    return [term, "-e", fm, path]


def _collect_ordered_terminals(
    env: Optional[Dict[str, str]],
) -> List[str]:
    """Return ordered, display-compatible terminal executables on PATH."""
    path_env = env.get("PATH") if env else None
    is_x11_only = bool(
        env and env.get("DISPLAY") and not env.get("WAYLAND_DISPLAY")
    )
    ordered_terms: List[str] = []
    seen_names: Set[str] = set()

    env_term = (env.get("TERMINAL") or "").strip() if env else ""
    if (
        env_term
        and Path(env_term).name != "xdg-terminal-exec"
        and not any(ch.isspace() for ch in env_term)
        and shutil.which(env_term, path=path_env)
    ):
        ordered_terms.append(env_term)
        seen_names.add(Path(env_term).name)

    for term in _TERMINAL_EMULATORS:
        if term == "foot" and is_x11_only:
            continue
        if term in seen_names:
            continue
        if shutil.which(term, path=path_env):
            ordered_terms.append(term)
            seen_names.add(term)

    return ordered_terms


def _get_terminal_file_manager_candidates(
    target: str, env: Optional[Dict[str, str]] = None
) -> List[List[str]]:
    """Return command candidates for terminal-based file managers."""
    path_env = env.get("PATH") if env else None
    available_fms = [
        fm for fm in _TERMINAL_FILE_MANAGERS
        if shutil.which(fm, path=path_env)
    ]
    if not available_fms:
        return []

    candidates: List[List[str]] = []
    if shutil.which("xdg-terminal-exec", path=path_env):
        candidates.extend(
            ["xdg-terminal-exec", fm, target] for fm in available_fms
        )

    for term in _collect_ordered_terminals(env):
        term_key = Path(term).name
        for fm in available_fms:
            cmd = _build_terminal_command(term_key, fm, target)
            cmd[0] = term
            candidates.append(cmd)

    return candidates


# =============================================================================
# FUNCTIONS
# =============================================================================


def open_folder(folder_path: Optional[Path] = None) -> None:
    """Resolve and open the selected folder in the file manager.

    If no folder is provided, attempt to open the archive output
    directory.  Display a user-facing warning if the folder does
    not exist or cannot be opened automatically.

    Args:
        folder_path (Optional[Path]): Specific path to open.
            Defaults to None.

    """
    try:
        if folder_path is None:
            # Use the raw stored path or compute the default without calling
            # get_zip_output_dir(), which always calls mkdir() and would
            # silently recreate a folder the user just deleted.
            folder_path = (
                Archive.ZIP_OUTPUT_DIR
                if Archive.ZIP_OUTPUT_DIR is not None
                else Archive._get_default_output_dir()
            )

        if folder_path is None:
            LOGGER.warning("No folder path available to open")
            show_warning(
                title="Caution",
                message="Folder Not Found",
                details=(
                    "The selected folder could not be "
                    "found.\n\n"
                    "It may have been moved or deleted."
                ),
            )
            return

        folder = folder_path.resolve()

        if not folder.exists():
            LOGGER.warning("Selected folder missing: %s", folder)
            show_warning(
                title="Caution",
                message="Folder Not Found",
                details=(
                    "The selected folder could not be "
                    "found.\n\n"
                    "It may have been moved or deleted."
                ),
            )
            return

        _open_folder_platform(folder)
        LOGGER.debug("Dispatched open folder request: %s", folder)

    except FileNotFoundError as error:
        LOGGER.warning(
            "Failed to open folder: %s",
            error,
            exc_info=True,
        )
        show_warning(
            title="Caution",
            message="Failed to Open Folder",
            details=(
                "Atlas could not open the selected folder "
                "automatically.\n\n"
                "Please open it manually using your file "
                "manager."
            ),
        )

    except Exception as error:
        LOGGER.warning(
            "Failed to open folder: %s",
            error,
            exc_info=True,
        )
        show_warning(
            title="Caution",
            message="Failed to Open Folder",
            details=(
                "Atlas ran into an error while trying to "
                "open the selected folder.\n\n"
                "Please try again later."
            ),
        )


def _get_clean_desktop_environment() -> Dict[str, str]:
    """Sanitize environment variables for spawning desktop file managers.

    Frozen builds (PyInstaller/AppImage) and Atlas runtime settings
    modify variables such as ``LD_LIBRARY_PATH``, ``QT_PLUGIN_PATH``,
    ``QT_QPA_PLATFORM``, and ``GIO_MODULE_DIR``. If inherited by system
    utilities like ``xdg-open`` or KDE Dolphin, these overrides cause
    severe ABI mismatches, missing platform plugins, or crashes.

    Returns:
        Dict[str, str]: A cleaned copy of ``os.environ``.

    """
    env = os.environ.copy()

    # Restore saved *_ORIG values when present; otherwise strip Atlas/bundle
    # overrides while leaving untouched host variables (e.g. NixOS/DE theme)
    # intact.
    for var in _SANITIZED_ENV_VARS:
        orig_key = f"{var}_ORIG"
        if orig_key in env:
            env[var] = env.pop(orig_key)
        else:
            env.pop(var, None)

    for var in _OPTIONAL_ORIG_VARS:
        orig_key = f"{var}_ORIG"
        if orig_key in env:
            env[var] = env.pop(orig_key)

    if getattr(sys, "frozen", False):
        for var in ("PYTHONPATH", "PYTHONHOME", "_MEIPASS2"):
            env.pop(var, None)

    return env


def _get_linux_file_manager_candidates(
    folder_path: Path,
    env: Optional[Dict[str, str]] = None,
) -> List[List[str]]:
    """Return ordered command candidates to open a folder on Linux/POSIX.

    Detects the active desktop session (prioritizing KDE Plasma
    dispatchers when running on KDE), then standard generic dispatchers
    and direct GUI/terminal fallbacks.

    Args:
        folder_path (Path): Path to the folder to open.
        env (Optional[Dict[str, str]]): Cleaned environment dictionary.

    Returns:
        List[List[str]]: Candidate command arguments.

    """
    target = str(folder_path)
    if _is_kde():
        candidates = [
            ["xdg-open", target],
            ["kde-open6", target],
            ["kde-open5", target],
            ["kde-open", target],
            ["kioclient6", "exec", target],
            ["kioclient5", "exec", target],
            ["gio", "open", target],
            ["dolphin", target],
            ["krusader", target],
        ]
    else:
        candidates = [
            ["xdg-open", target],
            ["gio", "open", target],
            ["exo-open", target],
            ["dolphin", target],
            ["nautilus", target],
            ["thunar", target],
            ["pcmanfm-qt", target],
            ["pcmanfm", target],
            ["caja", target],
            ["nemo", target],
            ["spacefm", target],
            ["cosmic-files", target],
            ["pantheon-files", target],
            ["doublecmd", target],
        ]

    candidates.extend(
        _get_terminal_file_manager_candidates(target, env=env)
    )
    return candidates


def _spawn_opener_process(
    cmd: List[str], env: Dict[str, str]
) -> subprocess.Popen:
    """Spawn an opener command detached with null standard streams."""
    return subprocess.Popen(
        cmd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def _stop_timed_out_process(proc: subprocess.Popen) -> None:
    """Terminate or kill a timed-out dispatcher process without hanging."""
    try:
        proc.terminate()
        proc.wait(timeout=0.2)
    except subprocess.TimeoutExpired:
        proc.kill()
        try:
            proc.wait(timeout=0.2)
        except Exception:
            pass
    except Exception:
        pass


def _reap_process(proc: subprocess.Popen) -> None:
    """Wait for a detached child process so it leaves no zombie entry."""
    try:
        proc.wait()
    except Exception as exc:
        LOGGER.debug("Background opener reap error: %s", exc)


def _run_dispatcher_command(cmd: List[str], env: Dict[str, str]) -> bool:
    """Run a short-lived desktop dispatcher with a timeout guard."""
    exe = cmd[0]
    proc = _spawn_opener_process(cmd, env)
    try:
        returncode = proc.wait(timeout=OPENER_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        LOGGER.warning(
            "Opener '%s' timed out after %ds (likely D-Bus/portal hang); "
            "trying next candidate",
            exe,
            OPENER_TIMEOUT_SECONDS,
        )
        _stop_timed_out_process(proc)
        return False

    if returncode == 0 or (
        returncode is not None and not isinstance(returncode, int)
    ):
        return True

    LOGGER.debug("Opener '%s' failed (exit code %s)", exe, returncode)
    return False


def _run_detached_command(cmd: List[str], env: Dict[str, str]) -> bool:
    """Launch a foreground file manager and leave it detached once alive."""
    exe = cmd[0]
    proc = _spawn_opener_process(cmd, env)
    deadline = time.monotonic() + DIRECT_LAUNCH_GRACE_SECONDS

    while True:
        returncode = proc.poll()
        if returncode is not None:
            if returncode == 0 or not isinstance(returncode, int):
                return True
            LOGGER.debug(
                "Opener '%s' exited early (exit code %s)", exe, returncode
            )
            return False

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            threading.Thread(
                target=_reap_process, args=(proc,), daemon=True
            ).start()
            return True
        time.sleep(min(_DIRECT_POLL_INTERVAL, remaining))


def _run_linux_open(folder_path: Path) -> bool:
    """Execute candidate commands to open a folder on Linux/POSIX.

    Tries desktop dispatchers with a timeout guard to prevent D-Bus/portal
    hangs, then detached GUI and terminal file managers without terminating
    long-lived foreground windows.

    Args:
        folder_path (Path): Path to the folder to open.

    Returns:
        bool: True if a file manager was successfully spawned,
            False otherwise.

    """
    env = _get_clean_desktop_environment()
    candidates = _get_linux_file_manager_candidates(folder_path, env=env)

    for cmd in candidates:
        exe = cmd[0]
        exe_name = Path(exe).name
        # Always attempt xdg-open; for other tools require binary presence.
        if (
            exe_name != "xdg-open"
            and shutil.which(exe, path=env.get("PATH")) is None
        ):
            continue

        try:
            is_dispatcher = exe_name in _DISPATCHER_OPENERS
            opened = (
                _run_dispatcher_command(cmd, env)
                if is_dispatcher
                else _run_detached_command(cmd, env)
            )
            if opened:
                LOGGER.info("Opened folder using %s: %s", exe, folder_path)
                return True
        except Exception as exc:
            LOGGER.debug("Failed to execute '%s': %s", exe, exc)

    LOGGER.warning(
        "Could not open folder '%s' with any available file manager.",
        folder_path,
    )
    return False


def _show_open_folder_failed(folder_path: Path) -> None:
    """Display warning when no file manager could open the folder."""
    show_warning(
        title="Caution",
        message="Failed to Open Folder",
        details=(
            "Atlas could not find a supported file manager to open:\n\n"
            f"{folder_path}\n\n"
            "Please open this folder manually."
        ),
    )


def _dispatch_open_folder_warning(folder_path: Path) -> None:
    """Queue a folder-open warning onto the application's UI thread."""
    dispatcher = _OPEN_FOLDER_WARNING_DISPATCHER
    if dispatcher is None:
        dispatcher = _get_open_folder_warning_dispatcher()
    if dispatcher is not None:
        try:
            dispatcher.warning_requested.emit(folder_path)
            return
        except RuntimeError:
            # The application may have started shutdown between lookup and
            # emission. Avoid touching widgets from the daemon thread.
            LOGGER.debug(
                "Folder warning dispatcher was deleted during shutdown"
            )

    if threading.current_thread() is not threading.main_thread():
        LOGGER.warning(
            "Could not dispatch folder-open warning because the Qt UI is "
            "not available."
        )
        return

    try:
        _show_open_folder_failed(folder_path)
    except Exception as exc:
        LOGGER.debug("Could not show open folder failure dialog: %s", exc)


def _open_folder_platform(folder_path: Path) -> None:
    """Open a folder using the platform's native file manager.

    Dispatches to the appropriate OS command:
    - Windows: ``os.startfile``
    - macOS:   ``open``
    - Linux:   Candidate search (``xdg-open``, KDE ``dolphin``, etc.)
      in a daemon thread to prevent zombies, with environment
      sanitization for PyInstaller/AppImage compatibility.

    Args:
        folder_path (Path): Absolute path to open.

    """
    system = platform.system().lower()

    if system == "windows":
        start = getattr(os, "startfile", None)
        if start is not None:
            start(folder_path)
            LOGGER.info("Opened folder: %s", folder_path)
        else:
            LOGGER.warning("os.startfile not available on this platform.")
    elif system == "darwin":
        subprocess.call(["open", str(folder_path)])
        LOGGER.info("Opened folder: %s", folder_path)
    else:
        # Linux and other POSIX systems.
        _get_open_folder_warning_dispatcher()

        def _run_open() -> None:
            if not _run_linux_open(folder_path):
                _dispatch_open_folder_warning(folder_path)

        threading.Thread(target=_run_open, daemon=True).start()
