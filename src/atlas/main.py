"""Atlas | Entry Point.

Main entry point for the Atlas browser backup application.
Handles initialization, configuration verification, UI setup, and execution.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import logging
import sys

from atlas.args import is_cli_mode, parse_args

# =============================================================================
# LOGGING
# =============================================================================

_LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"

LOGGER = logging.getLogger(__name__)

# =============================================================================
# FUNCTIONS
# =============================================================================


def _rebind_root_log_streams() -> None:
    """Ensure root StreamHandlers do not keep a stale ``None`` stream."""
    if sys.stderr is None or not hasattr(sys.stderr, "write"):
        return
    for handler in logging.getLogger().handlers:
        if (
            isinstance(handler, logging.StreamHandler)
            and handler.stream is None
        ):
            handler.setStream(sys.stderr)


def _attach_windows_console() -> None:
    """Attach to parent console on Windows for GUI-subsystem CLI runs."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        if ctypes.windll.kernel32.AttachConsole(-1):
            if sys.stdout is None or not hasattr(sys.stdout, "write"):
                sys.stdout = open(
                    "CONOUT$", "w", encoding="utf-8", errors="replace"
                )
            if sys.stderr is None or not hasattr(sys.stderr, "write"):
                sys.stderr = open(
                    "CONOUT$", "w", encoding="utf-8", errors="replace"
                )
            _rebind_root_log_streams()
    except Exception:
        pass


def _prepare_console_and_logging(force_console: bool = False) -> None:
    """Attach Windows parent console when needed and initialize logging."""
    has_args = len(getattr(sys, "argv", None) or ()) > 1
    if force_console or has_args:
        _attach_windows_console()
    _rebind_root_log_streams()
    if sys.stderr is not None and hasattr(sys.stderr, "write"):
        logging.basicConfig(level=logging.INFO, format=_LOG_FORMAT)


def main() -> None:
    """Launch Atlas.

    Routes execution to either the CLI or GUI based on parsed arguments.
    """
    _prepare_console_and_logging()

    args = parse_args()

    if getattr(args, "quiet", False) or getattr(args, "json", False):
        logging.getLogger().setLevel(logging.ERROR)

    if is_cli_mode(args):
        _prepare_console_and_logging(force_console=True)
        from atlas.cli import run_cli

        sys.exit(run_cli(args))
    else:
        from atlas.gui import run_gui

        sys.exit(run_gui(args))


# Entry point
if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        LOGGER.error(
            "An unexpected error occurred: {}".format(error), exc_info=True
        )
        LOGGER.info(
            "Please check the error message and restart the application."
        )
        sys.exit(1)
