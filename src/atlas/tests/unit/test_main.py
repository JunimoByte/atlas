"""Atlas | Tests | Main.

Unit tests for main.py covering routing, version flag, and error handling.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import sys
from unittest.mock import patch

import pytest

from atlas import args, main

# =============================================================================
# TESTS — Routing & Version Flag
# =============================================================================


def test_main_version_flag(capsys: pytest.CaptureFixture) -> None:
    """Verify --version prints the version and exits cleanly."""
    with patch.object(sys, "argv", ["atlas", "--version"]):
        with pytest.raises(SystemExit) as exc_info:
            main.main()
        assert exc_info.value.code == 0
    captured = capsys.readouterr()
    expected_str = f"Atlas {args.VERSION}"
    assert expected_str in captured.out or expected_str in captured.err


def test_main_routes_to_cli() -> None:
    """Verify --cli flag routes execution to run_cli."""
    with patch.object(sys, "argv", ["atlas", "--cli"]):
        with patch("atlas.cli.run_cli", return_value=0) as mock_cli:
            with pytest.raises(SystemExit) as exc_info:
                main.main()
            assert exc_info.value.code == 0
            mock_cli.assert_called_once()


def test_main_routes_to_cli_on_list() -> None:
    """Verify --list flag routes execution to run_cli."""
    with patch.object(sys, "argv", ["atlas", "--list"]):
        with patch("atlas.cli.run_cli", return_value=0) as mock_cli:
            with pytest.raises(SystemExit) as exc_info:
                main.main()
            assert exc_info.value.code == 0
            mock_cli.assert_called_once()


def test_main_routes_to_gui() -> None:
    """Verify default invocation routes execution to run_gui."""
    with patch.object(sys, "argv", ["atlas"]):
        with patch("atlas.gui.run_gui", return_value=0) as mock_gui:
            with pytest.raises(SystemExit) as exc_info:
                main.main()
            assert exc_info.value.code == 0
            mock_gui.assert_called_once()


def test_main_routes_to_cli_on_browser() -> None:
    """Verify --browser flag routes execution to run_cli."""
    with patch.object(sys, "argv", ["atlas", "--browser", "firefox"]):
        with patch("atlas.cli.run_cli", return_value=0) as mock_cli:
            with pytest.raises(SystemExit) as exc_info:
                main.main()
            assert exc_info.value.code == 0
            mock_cli.assert_called_once()


def test_main_routes_to_cli_on_quiet() -> None:
    """Verify --quiet with --cli routes to run_cli and adjusts log level."""
    with patch.object(sys, "argv", ["atlas", "--cli", "--quiet"]):
        with patch("atlas.cli.run_cli", return_value=0) as mock_cli:
            with pytest.raises(SystemExit) as exc_info:
                main.main()
            assert exc_info.value.code == 0
            mock_cli.assert_called_once()


def test_main_routes_to_cli_on_json() -> None:
    """Verify --json flag routes execution to run_cli."""
    with patch.object(sys, "argv", ["atlas", "--json"]):
        with patch("atlas.cli.run_cli", return_value=0) as mock_cli:
            with pytest.raises(SystemExit) as exc_info:
                main.main()
            assert exc_info.value.code == 0
            mock_cli.assert_called_once()


def test_main_routes_to_cli_on_verify() -> None:
    """Verify --verify flag routes execution to run_cli."""
    with patch.object(sys, "argv", ["atlas", "--verify"]):
        with patch("atlas.cli.run_cli", return_value=0) as mock_cli:
            with pytest.raises(SystemExit) as exc_info:
                main.main()
            assert exc_info.value.code == 0
            mock_cli.assert_called_once()


def test_package_main_entry_point() -> None:
    """Verify atlas.__main__ delegates to main.main."""
    with patch("atlas.main.main") as mock_main:
        import runpy

        with patch.object(sys, "argv", ["atlas", "--version"]):
            runpy.run_module("atlas", run_name="__main__")
        mock_main.assert_called_once()


def test_attach_windows_console_safe() -> None:
    """Verify _attach_windows_console runs safely across platforms."""
    main._attach_windows_console()


def test_main_attaches_console_before_parse_args() -> None:
    """Ensure --version/--help flags attach console before argparse exits."""
    events: list[str] = []

    def record_attach() -> None:
        events.append("attach")

    def record_parse() -> None:
        events.append("parse")
        raise SystemExit(0)

    with patch.object(sys, "argv", ["atlas", "--version"]), patch.object(
        main, "_attach_windows_console", side_effect=record_attach
    ), patch.object(main, "parse_args", side_effect=record_parse):
        with pytest.raises(SystemExit) as exc_info:
            main.main()

    assert exc_info.value.code == 0
    assert events == ["attach", "parse"]


def test_main_skips_console_attach_for_gui_launch() -> None:
    """Ensure GUI launch without CLI flags skips attaching parent console."""
    with patch.object(sys, "argv", ["atlas"]), patch.object(
        main, "_attach_windows_console"
    ) as mock_attach, patch("atlas.gui.run_gui", return_value=0):
        with pytest.raises(SystemExit) as exc_info:
            main.main()

    assert exc_info.value.code == 0
    mock_attach.assert_not_called()


def test_rebind_root_log_streams_updates_none_stream() -> None:
    """Ensure root StreamHandlers with None bind to active stderr."""
    import io
    import logging

    root = logging.getLogger()
    stale_handler = logging.StreamHandler(None)
    stale_handler.stream = None
    buf = io.StringIO()
    root.addHandler(stale_handler)
    try:
        with patch.object(sys, "stderr", buf):
            main._rebind_root_log_streams()
            assert stale_handler.stream is buf
    finally:
        root.removeHandler(stale_handler)
