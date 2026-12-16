"""Atlas | Tests | Display | Window.

Unit tests for display/window.py.
Covers UIMode enum, progress computation, elapsed time formatting,
and UI mode switching. The real UiDialog is used; no .ui files are loaded.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import sys
from typing import Generator
from unittest.mock import MagicMock, patch

import pytest

from atlas.compatibility.qt import QtWidgets
from atlas.display.controller import ControllerState
from atlas.display.window import UIMode, Window

# =============================================================================
# FIXTURES
# =============================================================================


@pytest.fixture
def window(qapp: QtWidgets.QApplication) -> Generator[Window, None, None]:
    """Provide a Window with controller and show_warning patched out."""
    with patch("atlas.display.window.Controller") as mock_controller:
        ctrl = MagicMock()
        mock_controller.return_value = ctrl
        win = Window()
    return win


# =============================================================================
# TESTS — UIMode Enum
# =============================================================================


def test_uimode_has_four_states() -> None:
    """Verify that UIMode defines exactly four display states."""
    expected = {UIMode.IDLE, UIMode.SCANNING, UIMode.COMPLETED, UIMode.ERROR}
    assert set(UIMode) == expected


@pytest.mark.parametrize(
    "mode, expected_value",
    [
        (UIMode.IDLE, "idle"),
        (UIMode.SCANNING, "scanning"),
        (UIMode.COMPLETED, "completed"),
        (UIMode.ERROR, "error"),
    ],
)
def test_uimode_values(mode: UIMode, expected_value: str) -> None:
    """Verify that UIMode states map to the expected string values."""
    assert isinstance(mode.value, str)
    assert mode.value == expected_value


# =============================================================================
# TESTS — UI_MODE_CONFIG
# =============================================================================


def test_ui_mode_config_covers_all_modes(window: Window) -> None:
    """Verify that UI_MODE_CONFIG covers all UIMode states."""
    assert set(Window.UI_MODE_CONFIG.keys()) == set(UIMode)


def test_ui_mode_config_entries_are_tuples(window: Window) -> None:
    """Verify that UI_MODE_CONFIG entries are tuples."""
    for value in Window.UI_MODE_CONFIG.values():
        assert isinstance(value, tuple)


# =============================================================================
# TESTS — Window initialisation
# =============================================================================


def test_window_has_interface(window: Window) -> None:
    """Verify that the window has an interface attribute."""
    assert hasattr(window, "interface")


def test_window_has_controller(window: Window) -> None:
    """Verify that the window has a controller attribute."""
    assert hasattr(window, "controller")


def test_window_has_signals(window: Window) -> None:
    """Verify that the window has a signals attribute."""
    assert hasattr(window, "signals")


def test_window_initial_formatted_size(window: Window) -> None:
    """Verify that formatted_size is initially empty."""
    assert window.formatted_size == ""


def test_window_initial_latest_scanned_info(window: Window) -> None:
    """Verify that latest_scanned_info is initially empty."""
    assert window.latest_scanned_info == ""


# =============================================================================
# TESTS — Update Progress
# =============================================================================


@pytest.mark.parametrize(
    "current, total, expected, initial_val",
    [
        (5, 10, 50, 0),
        (10, 10, 100, 0),
        (200, 10, 100, 0),
        (0, 10, 0, 0),
        (5, 0, 42, 42),
        (5, -1, 42, 42),
    ],
)
def test_update_progress_states(
    window: Window, current: int, total: int, expected: int, initial_val: int
) -> None:
    """Verify progress calculation and value clamping."""
    window.interface.progress_bar.setValue(initial_val)
    window._update_progress(current, total)
    assert window.interface.progress_bar.value() == expected


def test_update_progress_never_regresses(window: Window) -> None:
    """Verify that progress bar value never decreases during an update."""
    window.interface.progress_bar.setValue(50)
    window._update_progress(3, 10)
    assert window.interface.progress_bar.value() == 50


def test_update_progress_animates_when_visible(window: Window) -> None:
    """Verify QPropertyAnimation is initiated when window is visible."""
    window.setVisible(True)
    window.interface.progress_bar.setValue(10)
    window._update_progress(5, 10)
    assert window._progress_anim is not None
    assert window._progress_anim.startValue() == 10
    assert window._progress_anim.endValue() == 50
    assert window._progress_anim.duration() == 300
    window._progress_anim.stop()
    window.setVisible(False)


def test_close_event_stops_active_animation(window: Window) -> None:
    """Verify that closeEvent stops any in-flight progress animation."""
    from unittest.mock import MagicMock, patch

    window.setVisible(True)
    window.interface.progress_bar.setValue(10)
    window._update_progress(5, 10)
    assert window._progress_anim is not None

    anim = window._progress_anim
    with patch.object(anim, "stop") as mock_stop:
        window.closeEvent(MagicMock())
        mock_stop.assert_called_once()
    window.setVisible(False)


# =============================================================================
# TESTS — Update Elapsed Time
# =============================================================================


def test_update_elapsed_time_sets_label(window: Window) -> None:
    """Verify that the elapsed time label is updated."""
    window._update_elapsed_time(90)
    text = window.interface.time_elapsed.text()
    assert "1m" in text and "30s" in text


def test_update_elapsed_time_uses_formatted_size_as_info(
    window: Window,
) -> None:
    """Verify that the formatted size is included in the time label."""
    window.formatted_size = "120 MB"
    window._update_elapsed_time(30)
    assert "120 MB" in window.interface.time_elapsed.text()


def test_update_elapsed_time_uses_scanned_info_when_no_size(
    window: Window,
) -> None:
    """Verify the fallback to scanned info in the time label."""
    window.formatted_size = ""
    window.latest_scanned_info = "Chrome / Default"
    window._update_elapsed_time(30)
    assert "Chrome / Default" in window.interface.time_elapsed.text()


def test_update_elapsed_time_skips_duplicate_update(window: Window) -> None:
    """Verify that redundant label updates are skipped."""
    window._update_elapsed_time(30)

    # use a sentinel to see if setText is called again
    call_count = []
    original_set = window.interface.time_elapsed.setText

    def wrap_set(t: str) -> None:
        """Wrap setText to track calls."""
        call_count.append(t)
        original_set(t)

    window.interface.time_elapsed.setText = wrap_set

    window._update_elapsed_time(30)
    assert call_count == []  # No re-render for identical text


# =============================================================================
# TESTS — Set UI Mode
# =============================================================================


def test_idle_mode_shows_description(window: Window) -> None:
    """Verify UI visibility in IDLE mode."""
    window._set_ui_mode(UIMode.IDLE)
    assert not window.interface.description.isHidden()


def test_idle_mode_hides_progress_bar(window: Window) -> None:
    """Verify that the progress bar is hidden in IDLE mode."""
    window._set_ui_mode(UIMode.IDLE)
    assert window.interface.progress_bar.isHidden()


# =============================================================================
# TESTS — Scanning Mode
# =============================================================================


def test_scanning_mode_shows_progress_bar(window: Window) -> None:
    """Verify UI visibility in SCANNING mode."""
    window._set_ui_mode(UIMode.SCANNING)
    assert not window.interface.progress_bar.isHidden()


def test_scanning_mode_hides_description(window: Window) -> None:
    """Verify that the description is hidden in SCANNING mode."""
    window._set_ui_mode(UIMode.SCANNING)
    assert window.interface.description.isHidden()


def test_scanning_mode_resets_progress_bar(window: Window) -> None:
    """Verify that the progress bar is reset in SCANNING mode."""
    window.interface.progress_bar.setValue(75)
    window._set_ui_mode(UIMode.SCANNING)
    assert window.interface.progress_bar.value() == 0


# =============================================================================
# TESTS — Completed Mode
# =============================================================================


def test_completed_mode_shows_completed_description(window: Window) -> None:
    """Verify UI visibility in COMPLETED mode."""
    window._set_ui_mode(UIMode.COMPLETED)
    assert not window.interface.completed_description.isHidden()


def test_completed_mode_hides_progress_bar(window: Window) -> None:
    """Verify that the progress bar is hidden in COMPLETED mode."""
    window._set_ui_mode(UIMode.COMPLETED)
    assert window.interface.progress_bar.isHidden()


# =============================================================================
# TESTS — Error Mode
# =============================================================================


def test_error_mode_shows_cancel_description(window: Window) -> None:
    """Verify UI visibility in ERROR mode."""
    window._set_ui_mode(UIMode.ERROR)
    assert not window.interface.cancel_description.isHidden()


def test_error_mode_sets_custom_text(window: Window) -> None:
    """Verify that the error text is displayed in ERROR mode."""
    window._set_ui_mode(UIMode.ERROR, error_text="Disk full.")
    assert window.interface.cancel_description.text() == "Disk full."


def test_error_mode_without_text_does_not_overwrite_label(
    window: Window,
) -> None:
    """Verify that the error label is preserved if no text is provided."""
    window.interface.cancel_description.setText("Original")
    window._set_ui_mode(UIMode.ERROR)
    assert window.interface.cancel_description.text() == "Original"


# =============================================================================
# TESTS — Scan, Complete, and _on_backup_started
# =============================================================================


def test_scan_delegates_to_controller(window: Window) -> None:
    """Verify that scan() initiates a backup."""
    window.scan()
    window.controller.start_backup.assert_called_once()


def test_on_backup_started_switches_to_scanning(window: Window) -> None:
    """Verify the UI transition when the backup starts."""
    window._on_backup_started()
    assert not window.interface.progress_bar.isHidden()
    assert window.interface.description.isHidden()


def test_complete_switches_to_completed(window: Window) -> None:
    """Verify the UI transition when the backup completes."""
    window.complete()
    assert not window.interface.completed_description.isHidden()


# =============================================================================
# TESTS — Signals
# =============================================================================


def test_estimated_size_signal_updates_attribute(window: Window) -> None:
    """Verify that the estimated size signal updates the window attribute."""
    window.signals.estimated_size.emit("256 MB")
    assert window.formatted_size == "256 MB"


def test_scanned_entries_signal_updates_attribute(window: Window) -> None:
    """Verify that the scanned entries signal updates the window attribute."""
    window.signals.scanned_entries.emit("Firefox / default")
    assert window.latest_scanned_info == "Firefox / default"


def test_close_event_running_declined_ignores_event(window: Window) -> None:
    """Verify closeEvent ignores the event when confirmation is declined."""
    window.controller.state = ControllerState.RUNNING
    mock_event = MagicMock()

    with patch("atlas.display.popup.show_question", return_value=False):
        window.closeEvent(mock_event)
        mock_event.ignore.assert_called_once()
        mock_event.accept.assert_not_called()


def test_close_event_running_confirmed_cancels_and_accepts(
    window: Window,
) -> None:
    """Verify closeEvent accepts and cleans up when confirmed."""
    window.controller.state = ControllerState.RUNNING
    mock_event = MagicMock()

    with patch(
        "atlas.display.popup.show_question", return_value=True
    ), patch.object(
        window, "_handle_cancel_button"
    ) as mock_cancel:
        window.closeEvent(mock_event)
        mock_cancel.assert_called_once()
        mock_event.accept.assert_called_once()


def test_close_event_waits_for_worker_shutdown_before_accepting(
    window: Window,
) -> None:
    """Verify a timed-out worker shutdown keeps the dialog open."""
    window.controller.state = ControllerState.RUNNING
    mock_event = MagicMock()

    with patch(
        "atlas.display.popup.show_question", return_value=True
    ), patch.object(
        window, "_handle_cancel_button"
    ), patch.object(
        window.controller, "cleanup", return_value=False
    ):
        window.closeEvent(mock_event)

    mock_event.ignore.assert_called_once()
    mock_event.accept.assert_not_called()
    assert (
        "Waiting for the backup to stop"
        in window.interface.time_elapsed.text()
    )


def test_reject_while_cancelling_keeps_dialog_open(window: Window) -> None:
    """Escape cannot bypass cleanup while a worker is still stopping."""
    window.controller.state = ControllerState.CANCELLING

    with patch.object(QtWidgets.QDialog, "reject") as mock_reject:
        window.reject()

    mock_reject.assert_not_called()
    assert (
        "Waiting for the backup to stop"
        in window.interface.time_elapsed.text()
    )


@pytest.mark.parametrize(
    "state",
    [
        ControllerState.SUCCESS,
        ControllerState.EMPTY,
        ControllerState.BLOCKED,
        ControllerState.FAILED,
    ],
)
def test_reject_cleans_up_controller_in_terminal_states(
    window: Window, state: ControllerState
) -> None:
    """Escape in post-worker states must clean up or defer before closing."""
    window.controller.state = state

    with patch.object(
        window.controller, "cleanup", return_value=False
    ) as mock_cleanup, patch.object(
        QtWidgets.QDialog, "reject"
    ) as mock_reject:
        window.reject()

    mock_cleanup.assert_called_once()
    mock_reject.assert_not_called()
    assert (
        "Waiting for the backup to stop"
        in window.interface.time_elapsed.text()
    )

    with patch.object(
        window.controller, "cleanup", return_value=True
    ) as mock_cleanup, patch.object(
        QtWidgets.QDialog, "reject"
    ) as mock_reject:
        window.reject()

    mock_cleanup.assert_called_once()
    mock_reject.assert_called_once()


# =============================================================================
# TEST EXECUTION
# =============================================================================

if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
