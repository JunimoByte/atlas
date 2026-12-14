"""Unit tests for the UiDialog class in atlas.ui.interface.

Verifies that setup_ui correctly creates and exposes all required widget
attributes on the dialog.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import sys
from typing import Generator

import pytest

from atlas.compatibility.qt import QtWidgets
from atlas.ui.interface import UiDialog

# =============================================================================
# FIXTURES
# =============================================================================


@pytest.fixture(scope="session")
def app() -> Generator[QtWidgets.QApplication, None, None]:
    """Provide session-scoped QApplication instance for Qt widgets."""
    app_instance = QtWidgets.QApplication.instance()
    if app_instance is None:
        app_instance = QtWidgets.QApplication([])
    return app_instance


@pytest.fixture
def ui_dialog(app: QtWidgets.QApplication) -> UiDialog:
    """Provide a fresh UiDialog instance for each test."""
    return UiDialog()


@pytest.fixture
def mock_window(app: QtWidgets.QApplication) -> QtWidgets.QWidget:
    """Provide a real QtWidgets.QWidget to act as parent for UI creation."""
    return QtWidgets.QWidget()


# =============================================================================
# TESTS
# =============================================================================


def test_setup_ui_creates_all_elements(
    ui_dialog: UiDialog, mock_window: QtWidgets.QWidget
) -> None:
    """setup_ui should create all expected widget attributes on dialog.

    Checks that every label, button box, progress bar, and backdrop
    element is present and accessible after calling setup_ui.
    """
    ui_dialog.setup_ui(mock_window)

    required_attributes = [
        "title",
        "description",
        "progress_description",
        "completed_description",
        "cancel_description",
        "time_elapsed",
        "selection",
        "progress_bar",
        "backdrop",
    ]

    for attr in required_attributes:
        assert hasattr(ui_dialog, attr), f"UiDialog missing attribute: {attr}"

    assert ui_dialog.backdrop.objectName() == "Backdrop"
    assert ui_dialog.content_container.objectName() == "ContentContainer"


def test_content_container_scales_and_centers_when_enlarged(
    app: QtWidgets.QApplication,
    ui_dialog: UiDialog,
    mock_window: QtWidgets.QWidget,
) -> None:
    """Content container matches base size, expands gently, then centers."""
    ui_dialog.setup_ui(mock_window)
    mock_window.setMaximumSize(16777215, 16777215)
    mock_window.show()
    try:
        mock_window.resize(407, 290)
        app.processEvents()
        geom_default = ui_dialog.content_container.geometry()
        assert (geom_default.width(), geom_default.height()) == (407, 290)

        mock_window.resize(450, 300)
        app.processEvents()
        geom_mid = ui_dialog.content_container.geometry()
        assert geom_mid.width() == 450
        assert 290 <= geom_mid.height() <= 310
        ui_dialog.update_container_style(mock_window.size(), dark=True)
        assert ui_dialog.content_container.styleSheet() == ""

        mock_window.resize(1920, 1080)
        app.processEvents()
        geom_max = ui_dialog.content_container.geometry()
        assert (geom_max.width(), geom_max.height()) == (480, 310)
        assert geom_max.x() == (1920 - 480) // 2
        assert geom_max.y() == (1080 - 310) // 2
        ui_dialog.update_container_style(mock_window.size(), dark=True)
        card_qss = ui_dialog.content_container.styleSheet()
        assert "border-radius: 12px" in card_qss
    finally:
        mock_window.close()


def test_linux_uses_resizable_window_type_for_wm_tiling(
    monkeypatch: pytest.MonkeyPatch,
    ui_dialog: UiDialog,
    mock_window: QtWidgets.QWidget,
) -> None:
    """Linux uses a resizable Window so tiling WMs tile without probing."""
    from atlas.compatibility.qt import QtCore

    monkeypatch.setattr(sys, "platform", "linux")

    ui_dialog.setup_ui(mock_window)

    win_type = mock_window.windowFlags() & QtCore.Qt.WindowType.WindowType_Mask
    assert win_type == QtCore.Qt.WindowType.Window
    assert mock_window.maximumWidth() > 407
    assert mock_window.maximumHeight() > 290


def test_windows_uses_fixed_dialog(
    monkeypatch: pytest.MonkeyPatch,
    ui_dialog: UiDialog,
    mock_window: QtWidgets.QWidget,
) -> None:
    """Windows retains a fixed-size Dialog window."""
    from atlas.compatibility.qt import QtCore

    monkeypatch.setattr(sys, "platform", "win32")

    ui_dialog.setup_ui(mock_window)

    win_type = mock_window.windowFlags() & QtCore.Qt.WindowType.WindowType_Mask
    assert win_type == QtCore.Qt.WindowType.Dialog
    assert (mock_window.maximumWidth(), mock_window.maximumHeight()) == (
        407,
        290,
    )


# =============================================================================
# TEST EXECUTION
# =============================================================================

if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
