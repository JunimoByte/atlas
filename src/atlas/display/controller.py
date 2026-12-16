"""Atlas | Display | Controller.

Handles application logic, worker lifecycle, and state management.
Separates execution logic from the UI.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import logging
import time
from enum import Enum, auto
from typing import Any, Optional

from atlas.backup import worker as Backup  # noqa: N812
from atlas.compatibility.qt import QtCore
from atlas.display.signals import Signals

# =============================================================================
# LOGGING
# =============================================================================

LOGGER = logging.getLogger(__name__)

# =============================================================================
# CONSTANTS
# =============================================================================

THREAD_WAIT_TIMEOUT_MS = 2000
"""Timeout in milliseconds for worker thread shutdown."""

UPDATE_INTERVAL_MS = 300
"""Interval in milliseconds for elapsed time timer updates."""

# =============================================================================
# CLASSES
# =============================================================================


class ControllerState(Enum):
    """Machine state for the controller to track workflow lifecycle."""

    IDLE = auto()  # waiting for user action
    RUNNING = auto()  # pipeline active
    SUCCESS = auto()  # backup completed fully
    EMPTY = auto()  # no browsers found, valid no-op
    BLOCKED = auto()  # cannot proceed (disk full, permissions)
    CANCELLING = auto()  # user-requested stop
    FAILED = auto()  # crash, hang, or unhandled exception only


VALID_TRANSITIONS = {
    ControllerState.IDLE: {ControllerState.RUNNING},
    ControllerState.RUNNING: {
        ControllerState.SUCCESS,
        ControllerState.EMPTY,
        ControllerState.BLOCKED,
        ControllerState.CANCELLING,
        ControllerState.FAILED,
    },
    ControllerState.SUCCESS: {ControllerState.IDLE},
    ControllerState.EMPTY: {ControllerState.IDLE},
    ControllerState.BLOCKED: {ControllerState.IDLE},
    ControllerState.CANCELLING: {ControllerState.IDLE, ControllerState.FAILED},
    ControllerState.FAILED: {ControllerState.IDLE},
}


class Controller(QtCore.QObject):
    """Control the backup workflow and manage the worker thread.

    Responsibilities:
    - Manage QThread and Worker lifecycle
    - Route signals from Worker to Signals correctly
    - Track elapsed time
    - Maintain an airtight finite state machine
    """

    def __init__(
        self,
        signals: Signals,
        parent: Optional[QtCore.QObject] = None,
    ) -> None:
        """Initialize the Controller."""
        super().__init__(parent)
        self.signals = signals

        self.worker: Optional[Backup.Worker] = None
        self._worker_thread: Optional[QtCore.QThread] = None

        self.elapsed_timer = QtCore.QTimer(self)
        self.elapsed_timer.timeout.connect(self._tick)
        self.elapsed_start_time: float = 0.0

        self.state: ControllerState = ControllerState.IDLE

    # =========================================================================
    # PRIVATE
    # =========================================================================

    def _set_state(self, new_state: ControllerState) -> bool:
        """Centralized FSM validation and state mutation."""
        if self.state == new_state:
            return True

        if new_state not in VALID_TRANSITIONS.get(self.state, set()):
            LOGGER.error(
                "Invalid FSM transition rejected: %s -> %s",
                self.state.name,
                new_state.name,
            )
            return False

        LOGGER.debug(
            "State transition: %s -> %s", self.state.name, new_state.name
        )
        self.state = new_state
        return True

    def _force_state(
        self, new_state: ControllerState, reason: str = ""
    ) -> None:
        """Bypass FSM validation for shutdown and recovery paths.

        Used where safety takes priority over strict correctness,
        such as forced shutdowns or error recovery.
        """
        LOGGER.warning(
            "FORCED state transition: %s -> %s (%s)",
            self.state.name,
            new_state.name,
            reason,
        )
        self.state = new_state

    def _force_idle(self, reason: str = "") -> None:
        """Force transition to IDLE state."""
        self._force_state(ControllerState.IDLE, reason)

    def start_backup(self) -> None:
        """Start the backup process if not already running."""
        if self.state != ControllerState.IDLE:
            LOGGER.warning("Backup already in progress, ignoring request")
            return

        if not self._set_state(ControllerState.RUNNING):
            return

        LOGGER.info("Starting backup process")
        self.signals.backup_started.emit()

        try:
            self._start_elapsed_timer()
            self._deploy_worker()
        except Exception as error:
            LOGGER.error("Failed to start backup: %s", error)
            self._set_state(ControllerState.FAILED)
            self._request_worker_shutdown()
            self.signals.worker_error.emit(
                "Failed to initialize the backup process."
            )

    def cancel_backup(self) -> bool:
        """Request cancellation of the current backup operation.

        Cancellation is deliberately non-blocking here so the UI can remain
        responsive while a filesystem operation reaches a cancellation point.
        Window shutdown uses :meth:`cleanup` to wait for the worker thread
        before allowing the dialog to close.
        """
        if not self._set_state(ControllerState.CANCELLING):
            return False

        LOGGER.info("Cancelling backup")
        self._stop_elapsed_timer()
        return self._request_worker_shutdown()

    def reset(self) -> None:
        """Explicitly recover from a FAILED state back to idle."""
        if self.state == ControllerState.FAILED:
            self._set_state(ControllerState.IDLE)

    def cleanup(self) -> bool:
        """Stop the worker thread before application exit.

        Returns:
            ``True`` once no active worker thread remains. ``False`` when a
            cooperative cancellation did not finish within the shutdown
            timeout. Callers must keep the UI alive in that case; destroying
            a running ``QThread`` can crash the application or leave Python
            work running after the window has closed.
        """
        self._stop_elapsed_timer()
        has_worker_context = bool(self.worker or self._worker_thread)

        if self.state != ControllerState.IDLE or has_worker_context:
            if self.state != ControllerState.CANCELLING:
                self._force_state(
                    ControllerState.CANCELLING, "application shutdown"
                )

            if not self._request_worker_shutdown(wait=True):
                return False

        # No worker can emit into the UI after a successful wait. Blocking
        # prevents stale, already-queued UI signals from updating a dialog
        # that is about to be destroyed.
        self.signals.blockSignals(True)
        self._force_idle("application shutdown complete")
        return True

    # =========================================================================
    # WORKER MANAGEMENT
    # =========================================================================

    def _deploy_worker(self) -> None:
        """Create and start the worker thread."""
        if self.worker or self._worker_thread:
            if not self._request_worker_shutdown(wait=True):
                raise RuntimeError("Previous backup worker is still stopping")

        self.worker = Backup.Worker()
        self._worker_thread = QtCore.QThread(self)
        self.worker.moveToThread(self._worker_thread)

        # Let QObject parent/child system handle signal disconnection natively
        self.worker.scanned_entries.connect(self.signals.scanned_entries)
        self.worker.estimated_size.connect(self.signals.estimated_size)
        self.worker.progress.connect(self.signals.progress)
        self.worker.disk_space_error.connect(self._handle_disk_space_error)
        self.worker.no_browsers_found.connect(self._handle_no_browsers)
        self.worker.failed.connect(self._handle_worker_failure)
        self.worker.done.connect(self._handle_worker_completion)

        self._worker_thread.started.connect(self.worker.run)

        # Clean up Python references before Qt queues C++ destruction.
        # Connection order matters: finished fires slots in connect order.
        self._worker_thread.finished.connect(self._handle_thread_finished)
        self._worker_thread.finished.connect(self.worker.deleteLater)
        self._worker_thread.finished.connect(self._worker_thread.deleteLater)

        self._worker_thread.start()
        LOGGER.info("Worker thread deployed")

    def _detach_stopped_worker(
        self, worker: Optional[Any], worker_thread: Optional[Any]
    ) -> None:
        """Disconnect finished signal, schedule deletion, and clear refs."""
        if worker_thread is not None:
            try:
                worker_thread.finished.disconnect(self._handle_thread_finished)
            except (RuntimeError, TypeError, AttributeError):
                pass
            try:
                worker_thread.deleteLater()
            except (RuntimeError, AttributeError):
                pass
        if worker is not None:
            try:
                worker.deleteLater()
            except (RuntimeError, AttributeError):
                pass
        self.worker = None
        self._worker_thread = None

    def _request_worker_shutdown(self, wait: bool = False) -> bool:
        """Issue termination commands to active worker context safely."""
        if not self.worker and not self._worker_thread:
            return True

        worker = self.worker
        worker_thread = self._worker_thread

        if worker:
            try:
                worker.cancel()
            except Exception as e:
                LOGGER.warning("Worker cancel failed: %s", e)

        if worker_thread and worker_thread.isRunning():
            try:
                worker_thread.requestInterruption()
            except AttributeError:
                # Older Qt bindings may not expose interruption requests.
                pass
            worker_thread.quit()
            if wait and not worker_thread.wait(THREAD_WAIT_TIMEOUT_MS):
                LOGGER.warning(
                    "Worker thread did not stop within %d ms.",
                    THREAD_WAIT_TIMEOUT_MS,
                )
                return False

        if wait:
            self._detach_stopped_worker(worker, worker_thread)
        return True

    def _quit_worker_thread(self) -> None:
        """Request a clean worker-thread exit without re-cancelling work."""
        if self._worker_thread and self._worker_thread.isRunning():
            self._worker_thread.quit()

    def _handle_worker_completion(self) -> None:
        """Acknowledge normal completion of the worker.

        This is connected to ``worker.done`` and only fires for a
        successful pipeline completion.
        """
        if self.state != ControllerState.RUNNING:
            return

        if not self._set_state(ControllerState.SUCCESS):
            return

        LOGGER.info("Worker finished task")
        self._stop_elapsed_timer()
        self._quit_worker_thread()

    def _handle_worker_failure(self, message: str) -> None:
        """Handle worker-level failures that should fail the run."""
        if self.state == ControllerState.CANCELLING:
            return

        if self.state != ControllerState.RUNNING:
            LOGGER.warning(
                "Ignoring worker failure outside RUNNING state: %s",
                self.state.name,
            )
            return

        if not self._set_state(ControllerState.FAILED):
            return

        LOGGER.error("Worker reported failure: %s", message)
        self._stop_elapsed_timer()
        self._quit_worker_thread()
        self.signals.worker_error.emit(message)

    def _handle_thread_finished(self) -> None:
        """Evaluate final thread lifetime and fire bound states to the FSM."""
        sender = self.sender()
        if sender is not None and sender is not self._worker_thread:
            LOGGER.debug(
                "Ignoring stale finished signal from previous worker thread"
            )
            return

        self.worker = None
        self._worker_thread = None

        last_state = self.state

        if last_state == ControllerState.SUCCESS:
            self._set_state(ControllerState.IDLE)
            self.signals.backup_finished.emit()

        elif last_state == ControllerState.EMPTY:
            self._set_state(ControllerState.IDLE)

        elif last_state == ControllerState.BLOCKED:
            self._set_state(ControllerState.IDLE)

        elif last_state == ControllerState.CANCELLING:
            self._set_state(ControllerState.IDLE)
            self.signals.backup_cancelled.emit()

        elif last_state == ControllerState.FAILED:
            # Sticky, stays FAILED until reset() is called explicitly.
            LOGGER.error(
                "Pipeline ended in FAILED state. Call reset() to recover."
            )

        elif last_state == ControllerState.RUNNING:
            # Thread exited without a completion marker, unexpected crash.
            self._set_state(ControllerState.FAILED)
            LOGGER.error("Worker thread terminated unexpectedly")
            self._stop_elapsed_timer()
            self.signals.worker_error.emit(
                "The backup process experienced an unexpected error."
            )

    def _handle_disk_space_error(self, required: str, available: str) -> None:
        """Handle insufficient disk space, valid constraint, not a crash."""
        if not self._set_state(ControllerState.BLOCKED):
            return

        self._stop_elapsed_timer()
        self._quit_worker_thread()
        self.signals.disk_space_error.emit(required, available)

    def _handle_no_browsers(self) -> None:
        """Handle no browsers found, valid no-op, not a crash."""
        if not self._set_state(ControllerState.EMPTY):
            return

        self._stop_elapsed_timer()
        self._quit_worker_thread()
        self.signals.no_browsers_found.emit()

    # =========================================================================
    # ELAPSED TIMER
    # =========================================================================

    def _start_elapsed_timer(self) -> None:
        """Start the timer for elapsed time tracking safely."""
        self.elapsed_start_time = time.monotonic()
        try:
            if self.elapsed_timer and not self.elapsed_timer.isActive():
                self.elapsed_timer.start(UPDATE_INTERVAL_MS)
        except RuntimeError:
            pass

    def _stop_elapsed_timer(self) -> None:
        """Stop the elapsed timer safely."""
        try:
            if self.elapsed_timer and self.elapsed_timer.isActive():
                self.elapsed_timer.stop()
        except RuntimeError:
            pass

    def _tick(self) -> None:
        """Calculate elapsed time and emit."""
        if self.state != ControllerState.RUNNING:
            return

        elapsed = int(time.monotonic() - self.elapsed_start_time)
        if elapsed < 0:
            self.elapsed_start_time = time.monotonic()
            elapsed = 0
        self.signals.elapsed_time.emit(elapsed)
