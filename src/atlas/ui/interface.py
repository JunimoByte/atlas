"""Atlas | UI Dialog.

Defines the main dialog UI for Atlas, including labels, progress bar,
and buttons.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import logging
import sys
from typing import Tuple

from atlas.args import VERSION
from atlas.compatibility.qt import QtCore, QtGui, QtWidgets

# =============================================================================
# LOGGING
# =============================================================================

LOGGER = logging.getLogger(__name__)

# =============================================================================
# CONSTANTS
# =============================================================================

_WINDOW_FLAGS = (
    QtCore.Qt.WindowType.Dialog
    | QtCore.Qt.WindowType.CustomizeWindowHint
    | QtCore.Qt.WindowType.WindowTitleHint
    | QtCore.Qt.WindowType.WindowCloseButtonHint
    | QtCore.Qt.WindowType.WindowMinimizeButtonHint
)

_LINUX_WINDOW_FLAGS = (
    QtCore.Qt.WindowType.Window
    | QtCore.Qt.WindowType.CustomizeWindowHint
    | QtCore.Qt.WindowType.WindowTitleHint
    | QtCore.Qt.WindowType.WindowCloseButtonHint
    | QtCore.Qt.WindowType.WindowMinimizeButtonHint
)

_LAYOUT_MARGINS: Tuple[int, int, int, int] = (20, 10, 20, 20)
_CARD_LAYOUT_MARGINS: Tuple[int, int, int, int] = (28, 22, 28, 24)
_LAYOUT_SPACING: int = 6
_WINDOW_MIN_SIZE: Tuple[int, int] = (407, 290)
_CONTAINER_MAX_SIZE: Tuple[int, int] = (480, 310)
_CARD_THRESHOLD_MARGIN: int = 40

_CONTENT_LABELS: Tuple[Tuple[str, str], ...] = (
    ("description", "Description"),
    ("progress_description", "ProgressDescription"),
    ("completed_description", "CompletedDescription"),
    ("cancel_description", "CancelDescription"),
)

# =============================================================================
# CLASSES
# =============================================================================


class UiDialog:
    """Main dialog UI for Atlas.

    Includes backdrop, buttons, labels, and a progress bar.
    Layout-driven design that scales on resize and high-DPI displays.
    """

    def setup_ui(self, main_dialog: QtWidgets.QDialog) -> None:
        """Initialize and arrange all UI components for the main dialog.

        Sets up the backdrop, layout, labels, progress bar, and buttons.
        The window is fixed at _WINDOW_MIN_SIZE and cannot be resized
        or maximized.

        Args:
            main_dialog: The parent widget to attach all components to.

        """
        try:
            from atlas.lib.themes import _is_tiling_wm

            main_dialog.setObjectName("MainDialog")

            if _is_tiling_wm() or sys.platform.startswith("linux"):
                # Linux desktops and tiling WMs expect a normal, resizable
                # window so compositors (including i3 in Flatpak) tile or
                # maximize cleanly, with ContentContainer centering the UI.
                main_dialog.setMinimumSize(*_WINDOW_MIN_SIZE)
                main_dialog.resize(*_WINDOW_MIN_SIZE)
                flags = (
                    QtCore.Qt.WindowType.Window
                    if _is_tiling_wm()
                    else _LINUX_WINDOW_FLAGS
                )
                main_dialog.setWindowFlags(flags)
            else:
                # Windows / macOS use a fixed-size, custom-decorated dialog.
                main_dialog.setFixedSize(*_WINDOW_MIN_SIZE)
                main_dialog.setWindowFlags(_WINDOW_FLAGS)

            self._setup_backdrop(main_dialog)

            outer_layout = QtWidgets.QVBoxLayout(main_dialog)
            outer_layout.setContentsMargins(0, 0, 0, 0)
            outer_layout.setSpacing(0)
            outer_layout.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)

            container = QtWidgets.QWidget(main_dialog)
            container.setObjectName("ContentContainer")
            container.setMinimumSize(*_WINDOW_MIN_SIZE)
            container.setMaximumSize(*_CONTAINER_MAX_SIZE)
            container.setSizePolicy(
                QtWidgets.QSizePolicy.Policy.Expanding,
                QtWidgets.QSizePolicy.Policy.Expanding,
            )
            outer_layout.addWidget(container)
            self.content_container = container

            layout = QtWidgets.QVBoxLayout(container)
            layout.setContentsMargins(*_LAYOUT_MARGINS)
            layout.setSpacing(_LAYOUT_SPACING)
            self.content_layout = layout
            self._card_state: tuple[bool, bool] | None = None

            self._setup_labels(container, layout)
            self._setup_progress_bar(layout)
            self._setup_buttons(layout)

            self.retranslate_ui(main_dialog)
            QtCore.QMetaObject.connectSlotsByName(main_dialog)

            LOGGER.debug("UI setup completed successfully.")
        except Exception as error:
            LOGGER.error("Failed to setup UI: %s", error, exc_info=True)
            raise

    def update_container_style(
        self, window_size: QtCore.QSize, dark: bool
    ) -> None:
        """Apply a subtle card frame when the window is enlarged/maximized."""
        container = getattr(self, "content_container", None)
        layout = getattr(self, "content_layout", None)
        if container is None or layout is None:
            return

        is_expanded = (
            window_size.width()
            > _CONTAINER_MAX_SIZE[0] + _CARD_THRESHOLD_MARGIN
            or window_size.height()
            > _CONTAINER_MAX_SIZE[1] + _CARD_THRESHOLD_MARGIN
        )
        state = (is_expanded, dark)
        if state == getattr(self, "_card_state", None):
            return
        self._card_state = state

        if not is_expanded:
            container.setStyleSheet("")
            layout.setContentsMargins(*_LAYOUT_MARGINS)
            return

        bg = (
            "rgba(255, 255, 255, 0.04)"
            if dark
            else "rgba(255, 255, 255, 0.72)"
        )
        border = (
            "rgba(255, 255, 255, 0.10)"
            if dark
            else "rgba(0, 0, 0, 0.10)"
        )
        layout.setContentsMargins(*_CARD_LAYOUT_MARGINS)
        container.setStyleSheet(
            "QWidget#ContentContainer {"
            f" background-color: {bg};"
            f" border: 1px solid {border};"
            " border-radius: 12px;"
            "}"
        )

    def _setup_backdrop(self, parent: QtWidgets.QWidget) -> None:
        """Create the backdrop label behind all other UI elements."""
        self.backdrop = QtWidgets.QLabel(parent)
        self.backdrop.setObjectName("Backdrop")
        self.backdrop.setGeometry(parent.rect())
        self.backdrop.lower()

    def _setup_labels(
        self, parent: QtWidgets.QWidget, layout: QtWidgets.QVBoxLayout
    ) -> None:
        """Set up the title, content area, and time-elapsed labels.

        Args:
            parent: The parent widget providing the base font.
            layout: The top-level layout to add all labels into.

        """
        base_font = parent.font()

        self.title = self._make_label(
            parent,
            base_font,
            scale=1.4,
            name="Title",
        )
        layout.addWidget(self.title)

        # Area for mutually-exclusive status labels.
        content_area = QtWidgets.QWidget(parent)
        content_area.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding,
            QtWidgets.QSizePolicy.Policy.Expanding,
        )
        inner = QtWidgets.QVBoxLayout(content_area)
        inner.setContentsMargins(0, 6, 0, 0)
        inner.setSpacing(0)

        for attr_name, obj_name in _CONTENT_LABELS:
            label = self._make_label(
                parent,
                base_font,
                scale=1.1,
                name=obj_name,
                v_policy=QtWidgets.QSizePolicy.Policy.Expanding,
                align=(
                    QtCore.Qt.AlignmentFlag.AlignTop
                    | QtCore.Qt.AlignmentFlag.AlignLeft
                ),
            )
            setattr(self, attr_name, label)
            inner.addWidget(label)

        layout.addWidget(content_area, stretch=1)

        self.time_elapsed = self._make_label(
            parent,
            base_font,
            scale=0.9,
            name="TimeElapsed",
        )
        layout.addWidget(self.time_elapsed)
        layout.addSpacing(20)

    def _setup_progress_bar(self, layout: QtWidgets.QVBoxLayout) -> None:
        """Set up the progress bar and add it to the layout.

        The bar occupies 65 % of the row width, with empty space on
        the right to match the original fixed-size proportions.

        Args:
            layout: The top-level layout to add the progress bar into.

        """
        self.progress_bar = QtWidgets.QProgressBar()
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setObjectName("ProgressBar")
        self.progress_bar.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding,
            QtWidgets.QSizePolicy.Policy.Fixed,
        )

        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self.progress_bar, 65)
        row.addStretch(35)
        layout.addLayout(row)

    def _setup_buttons(self, layout: QtWidgets.QVBoxLayout) -> None:
        """Set up the OK/Cancel button box and add it to the layout.

        Args:
            layout: The top-level layout to add the button box into.

        """
        self.selection = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok
            | QtWidgets.QDialogButtonBox.StandardButton.Cancel,
            QtCore.Qt.Orientation.Horizontal,
        )
        self.selection.setCenterButtons(False)
        self.selection.setObjectName("Selection")
        layout.addWidget(self.selection)

    @staticmethod
    def _make_label(
        parent: QtWidgets.QWidget,
        base_font: QtGui.QFont,
        scale: float,
        name: str,
        v_policy: QtWidgets.QSizePolicy.Policy = (
            QtWidgets.QSizePolicy.Policy.Preferred
        ),
        align: QtCore.Qt.AlignmentFlag = (
            QtCore.Qt.AlignmentFlag.AlignLeft
            | QtCore.Qt.AlignmentFlag.AlignVCenter
        ),
    ) -> QtWidgets.QLabel:
        """Create a QLabel with scaled font, word wrap, and alignment.

        Args:
            parent: Parent widget.
            base_font: Base font to derive the scaled font from.
            scale: Multiplier applied to the base point size.
            name: QtCore.Qt object name for the label.
            v_policy: Vertical size policy for the label.
            align: Text alignment flags.

        Returns:
            A fully configured ``QtWidgets.QLabel`` instance.

        """
        font = QtGui.QFont(base_font)
        if font.pointSizeF() > 0:
            font.setPointSizeF(font.pointSizeF() * scale)
        elif font.pixelSize() > 0:
            font.setPixelSize(int(round(font.pixelSize() * scale)))

        label = QtWidgets.QLabel(parent)
        label.setFont(font)
        label.setWordWrap(True)
        label.setObjectName(name)
        label.setAlignment(align)
        label.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, v_policy)
        return label

    def retranslate_ui(self, main_dialog: QtWidgets.QDialog) -> None:
        """Apply localised text to all UI elements.

        Args:
            main_dialog: The main dialog widget whose title is also set.

        """
        tr = QtCore.QCoreApplication.translate

        main_dialog.setWindowTitle(tr("MainDialog", "Atlas"))
        self.title.setText(
            f'<span style="font-size:16pt;">'
            f'{tr("MainDialog", "Atlas")}</span> '
            f'<span style="font-size:11pt; vertical-align:super;">'
            f"{VERSION}</span>"
        )
        self.description.setText(
            tr(
                "MainDialog",
                "Atlas will automatically detect all installed web browsers "
                "and back up your user profiles into an output directory. "
                "Press \u201cOK\u201d to initiate the backup or "
                "\u201cCancel\u201d to exit.",
            )
        )
        self.progress_description.setText(
            tr(
                "MainDialog",
                "Backing up browser profiles. Performance may vary "
                "depending on your system\u2019s storage device.",
            )
        )
        self.completed_description.setText(
            tr(
                "MainDialog",
                "All browser profiles have been successfully backed up, "
                "compressed, and saved to the specified output folder. "
                "You may now close the application.",
            )
        )
        self.cancel_description.setText(
            tr(
                "MainDialog",
                "The backup operation was canceled. You may now safely "
                "close this window.",
            )
        )
        self.time_elapsed.setText(tr("MainDialog", "Time Elapsed: "))
