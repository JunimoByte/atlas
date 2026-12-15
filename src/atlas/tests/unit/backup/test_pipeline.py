"""Atlas | Tests | Backup | Pipeline.

Unit tests for backup/pipeline.py.
Covers scan, estimate, backup phases, cancellation, and retry logic.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import errno
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from atlas.backup.pipeline import (
    Pipeline,
    PipelineResult,
    _ProgressTracker,
)
from atlas.backup.profile import ProfileScanError

# =============================================================================
# FIXTURES
# =============================================================================


@pytest.fixture
def pipeline() -> Pipeline:
    """Return a Pipeline with no callbacks and a mocked browser list."""
    with patch(
        "atlas.backup.pipeline.browsers.grab",
        return_value={"Chrome": {}, "Firefox": {}},
    ):
        p = Pipeline()
    return p


@pytest.fixture
def empty_pipeline() -> Pipeline:
    """Return a Pipeline with no browsers."""
    with patch("atlas.backup.pipeline.browsers.grab", return_value={}):
        p = Pipeline()
    return p


def _windows_disk_full_error() -> OSError:
    """Create a Windows disk-full error that works on every test host."""
    error = OSError(0, "The disk is full")
    error.winerror = 39
    return error


# =============================================================================
# TESTS — Cancellation
# =============================================================================


def test_cancel_sets_flag(pipeline: Pipeline) -> None:
    """Verify that cancel() sets the internal flag."""
    assert pipeline._cancelled is False
    pipeline.cancel()
    assert pipeline._cancelled is True


@pytest.mark.parametrize(
    "pre_cancel, expected",
    [
        (True, True),
        (False, False),
    ],
)
def test_check_cancelled_state(
    pipeline: Pipeline, pre_cancel: bool, expected: bool
) -> None:
    """Verify the cancellation state check."""
    if pre_cancel:
        pipeline.cancel()
    assert pipeline.is_cancelled() is expected


@pytest.mark.parametrize(
    "method_name, call_args",
    [
        ("scan_profiles", []),
        ("estimate_size", [{"Chrome": [os.path.join("some", "path")]}]),
    ],
)
def test_cancelled_pipeline_returns_early(
    pipeline: Pipeline, method_name: str, call_args: list
) -> None:
    """Verify that methods return early when cancelled."""
    pipeline.cancel()
    result = getattr(pipeline, method_name)(*call_args)
    assert result in ({}, 0)


# =============================================================================
# TESTS — Emit
# =============================================================================


def test_emit_calls_callback(pipeline: Pipeline) -> None:
    """Verify that the callback is invoked with arguments."""
    mock = MagicMock()
    pipeline._emit(mock, "hello", 42)
    mock.assert_called_once_with("hello", 42)


def test_emit_does_nothing_when_callback_is_none(pipeline: Pipeline) -> None:
    """Ensure that no error occurs when the callback is None."""
    pipeline._emit(None, "arg")  # Should not raise


# =============================================================================
# TESTS — Retry operation
# =============================================================================


def test_retry_operation_succeeds_on_first_try(pipeline: Pipeline) -> None:
    """Verify that success returns immediately."""
    assert pipeline._retry_operation(lambda: 42) == 42


def test_retry_operation_retries_on_generic_error(pipeline: Pipeline) -> None:
    """Verify retry logic on transient errors."""
    call_count = {"n": 0}

    def flaky():
        """Fail twice before succeeding."""
        call_count["n"] += 1
        if call_count["n"] < 3:
            raise OSError("transient I/O error")
        return "ok"

    with patch("atlas.backup.pipeline.time.sleep"):
        result = pipeline._retry_operation(flaky)

    assert result == "ok"
    assert call_count["n"] == 3


def test_retry_operation_does_not_retry_permission_error(
    pipeline: Pipeline,
) -> None:
    """Verify that PermissionError is raised without retries."""
    call_count = {"n": 0}

    def raises():
        """Raise PermissionError always."""
        call_count["n"] += 1
        raise PermissionError("denied")

    with pytest.raises(PermissionError):
        pipeline._retry_operation(raises)

    assert call_count["n"] == 1


def test_retry_operation_raises_after_all_retries_fail(
    pipeline: Pipeline,
) -> None:
    """Verify that exhaustively failed retries raise an error."""
    with patch("atlas.backup.pipeline.time.sleep"):
        with pytest.raises(RuntimeError):
            pipeline._retry_operation(
                lambda: (_ for _ in ()).throw(RuntimeError("always fails"))
            )


# =============================================================================
# TESTS — Scan profiles
# =============================================================================


def test_scan_profiles_returns_dict(pipeline: Pipeline) -> None:
    """Verify that scan_profiles returns a dictionary."""
    with patch("atlas.backup.pipeline.Profile.find_profile", return_value=[]):
        result = pipeline.scan_profiles()
    assert isinstance(result, dict)


def test_scan_profiles_populates_matches(pipeline: Pipeline) -> None:
    """Verify that profile matches are populated."""
    with patch(
        "atlas.backup.pipeline.Profile.find_profile",
        return_value=[os.path.join("fake", "profile", "path")],
    ):
        result = pipeline.scan_profiles()

    assert len(result) > 0
    for paths in result.values():
        assert os.path.join("fake", "profile", "path") in paths


def test_scan_profiles_surfaces_profile_scan_error(
    pipeline: Pipeline,
) -> None:
    """A failed profile scan must not be reported as no profiles found."""
    with patch(
        "atlas.backup.pipeline.Profile.find_profile",
        side_effect=ProfileScanError("I/O failure"),
    ):
        with pytest.raises(ProfileScanError):
            pipeline.scan_profiles()


def test_run_returns_failed_when_profile_scan_fails(
    pipeline: Pipeline,
) -> None:
    """Pipeline run reports a profile scan failure as FAILED."""
    with patch.object(
        pipeline, "scan_profiles", side_effect=ProfileScanError("I/O failure")
    ):
        assert pipeline.run() == PipelineResult.FAILED


# =============================================================================
# TESTS — Estimate size
# =============================================================================


def test_estimate_size_sums_sizes(pipeline: Pipeline) -> None:
    """Verify size estimation and callback emission."""
    emitted = []
    pipeline.estimated_callback = emitted.append

    with patch(
        "atlas.backup.pipeline.Size.get_directory_size", return_value=1024
    ):
        with patch(
            "atlas.backup.pipeline.Size.format_size", return_value="1 KB"
        ):
            result = pipeline.estimate_size(
                {"Chrome": [os.path.join("path", "a")]}
            )

    assert result == 1024
    assert "1 KB" in emitted


def test_estimate_size_returns_zero_for_empty_matches(
    pipeline: Pipeline,
) -> None:
    """Verify that empty matches result in zero size."""
    result = pipeline.estimate_size({})
    assert result == 0


def test_estimate_size_blocks_on_scan_error(pipeline: Pipeline) -> None:
    """Verify that ScanError causes estimate_size to return -1."""
    from atlas.backup.size import ScanError

    with patch(
        "atlas.backup.pipeline.Size.get_directory_size",
        side_effect=ScanError("Inaccessible directory"),
    ):
        result = pipeline.estimate_size(
            {"Chrome": [os.path.join("path", "locked")]}
        )
    assert result == -1


# =============================================================================
# TESTS — Perform backup
# =============================================================================


def test_perform_backup_calls_compress_per_browser(pipeline: Pipeline) -> None:
    """Verify that compression is called per browser."""
    matches = {
        "Chrome": [os.path.join("path", "a")],
        "Firefox": [os.path.join("path", "b")],
    }
    with patch(
        "atlas.backup.pipeline.archive.compress",
        return_value=os.path.join("output", "Chrome.zip"),
    ) as mock_c:
        pipeline.perform_backup(matches)

    assert mock_c.call_count == 2


def test_perform_backup_emits_progress(pipeline: Pipeline) -> None:
    """Verify progress callback reporting."""
    calls = []
    pipeline.progress_callback = lambda cur, tot: calls.append((cur, tot))

    with patch(
        "atlas.backup.pipeline.archive.compress",
        return_value=os.path.join("out", "x.zip"),
    ):
        pipeline.perform_backup({"Chrome": ["p"]})

    assert calls == [(1, 1)]


def test_perform_backup_stops_on_cancel(pipeline: Pipeline) -> None:
    """Verify that backup stops when cancelled."""
    pipeline.cancel()
    with patch("atlas.backup.pipeline.archive.compress") as mock_c:
        result = pipeline.perform_backup({"Chrome": ["p"]})
    mock_c.assert_not_called()
    assert result is False


def test_perform_backup_returns_false_on_archive_failure(
    pipeline: Pipeline,
) -> None:
    """Return False when a browser archive could not be created."""
    with patch(
        "atlas.backup.pipeline.archive.compress",
        return_value=None,
    ):
        result = pipeline.perform_backup({"Chrome": ["p"]})

    assert result is False


def test_failed_archive_after_writing_data_does_not_complete_progress(
    pipeline: Pipeline,
) -> None:
    """A failed final archive must not report 100 percent progress."""
    emitted = []
    pipeline._total_bytes = 100
    pipeline.progress_callback = lambda cur, tot: emitted.append((cur, tot))

    def failed_compress(*args: object, **kwargs: object) -> None:
        progress_callback = kwargs["progress_callback"]
        assert progress_callback is not None
        progress_callback(100)
        return None

    with patch(
        "atlas.backup.pipeline.archive.compress", side_effect=failed_compress
    ):
        assert pipeline.perform_backup({"Chrome": ["/p"]}) is False

    assert all(current < total for current, total in emitted)


def test_cancelled_archive_after_writing_data_does_not_complete_progress(
    pipeline: Pipeline,
) -> None:
    """Cancellation after data writes must not report 100 percent progress."""
    emitted = []
    pipeline._total_bytes = 100
    pipeline.progress_callback = lambda cur, tot: emitted.append((cur, tot))

    def cancelled_compress(*args: object, **kwargs: object) -> None:
        progress_callback = kwargs["progress_callback"]
        assert progress_callback is not None
        progress_callback(100)
        pipeline.cancel()
        return None

    with patch(
        "atlas.backup.pipeline.archive.compress",
        side_effect=cancelled_compress,
    ):
        assert pipeline.perform_backup({"Chrome": ["/p"]}) is False

    assert all(current < total for current, total in emitted)


def test_progress_excludes_bytes_from_a_failed_archive(
    pipeline: Pipeline,
) -> None:
    """Progress for a later archive excludes bytes from an earlier failure."""
    emitted = []
    attempts = 0
    pipeline._total_bytes = 200
    pipeline.progress_callback = lambda cur, tot: emitted.append((cur, tot))

    def compress(*args: object, **kwargs: object) -> object:
        nonlocal attempts
        attempts += 1
        progress_callback = kwargs["progress_callback"]
        assert progress_callback is not None
        progress_callback(100)
        return None if attempts == 1 else Path("second.zip")

    with patch(
        "atlas.backup.pipeline.archive.compress", side_effect=compress
    ):
        assert pipeline.perform_backup(
            {"Chrome": ["/first"], "Firefox": ["/second"]}
        ) is False

    assert all(current <= 50 for current, _ in emitted)


# =============================================================================
# TESTS — Repr
# =============================================================================


def test_pipeline_repr(pipeline: Pipeline) -> None:
    """Verify the string representation of the pipeline."""
    r = repr(pipeline)
    assert "Pipeline" in r
    assert "cancelled" in r


# =============================================================================
# TESTS - Run outcome
# =============================================================================


def test_run_returns_success_when_backup_completes(pipeline: Pipeline) -> None:
    """Return SUCCESS when every pipeline stage completes."""
    with patch.object(
        pipeline, "scan_profiles", return_value={"Chrome": ["/p"]}
    ):
        with patch.object(pipeline, "estimate_size", return_value=1024):
            with patch.object(
                pipeline, "_verify_disk_space", return_value=True
            ):
                with patch.object(
                    pipeline, "perform_backup", return_value=True
                ):
                    result = pipeline.run()

    assert result == PipelineResult.SUCCESS


def test_run_returns_failed_when_backup_phase_fails(
    pipeline: Pipeline,
) -> None:
    """Return FAILED when the backup phase does not complete."""
    with patch.object(
        pipeline, "scan_profiles", return_value={"Chrome": ["/p"]}
    ):
        with patch.object(pipeline, "estimate_size", return_value=1024):
            with patch.object(
                pipeline, "_verify_disk_space", return_value=True
            ):
                with patch.object(
                    pipeline, "perform_backup", return_value=False
                ):
                    result = pipeline.run()

    assert result == PipelineResult.FAILED


def test_run_returns_no_browsers_found_when_scan_is_empty(
    pipeline: Pipeline,
) -> None:
    """Return NO_BROWSERS_FOUND when scanning finds no profiles."""
    with patch.object(pipeline, "scan_profiles", return_value={}):
        result = pipeline.run()

    assert result == PipelineResult.NO_BROWSERS_FOUND


def test_run_returns_insufficient_disk_space_when_check_fails(
    pipeline: Pipeline,
) -> None:
    """Return INSUFFICIENT_DISK_SPACE when free space is too low."""
    with patch.object(
        pipeline, "scan_profiles", return_value={"Chrome": ["/p"]}
    ):
        with patch.object(pipeline, "estimate_size", return_value=1024):
            with patch.object(
                pipeline, "_verify_disk_space", return_value=False
            ):
                result = pipeline.run()

    assert result == PipelineResult.INSUFFICIENT_DISK_SPACE


@pytest.mark.parametrize(
    "storage_error",
    [
        pytest.param(
            OSError(errno.ENOSPC, "No space left on device"),
            id="enospc",
        ),
        pytest.param(
            OSError(getattr(errno, "EDQUOT", errno.ENOSPC), "Quota exceeded"),
            id="edquot",
            marks=pytest.mark.skipif(
                not hasattr(errno, "EDQUOT"),
                reason="EDQUOT is not available on this platform",
            ),
        ),
        pytest.param(
            _windows_disk_full_error(),
            id="windows-handle-disk-full",
        ),
    ],
)
def test_run_returns_insufficient_disk_space_when_archive_exhausts_storage(
    pipeline: Pipeline, storage_error: OSError
) -> None:
    """Write-time storage exhaustion must retain its disk-space outcome."""
    pipeline._total_bytes = 1024

    with patch.object(
        pipeline, "scan_profiles", return_value={"Chrome": ["/p"]}
    ), patch.object(
        pipeline, "estimate_size", return_value=1024
    ), patch.object(
        pipeline, "_verify_disk_space", return_value=True
    ), patch(
        "atlas.backup.pipeline.archive.compress", side_effect=storage_error
    ):
        result = pipeline.run()

    assert result == PipelineResult.INSUFFICIENT_DISK_SPACE


def test_pipeline_target_browser_exact() -> None:
    """Verify target_browser matches exact browser name case-insensitively."""
    browser_data = {"Google Chrome": {}, "Firefox": {}, "Brave": {}}
    with patch(
        "atlas.backup.pipeline.browsers.grab", return_value=browser_data
    ):
        p = Pipeline(target_browser="firefox")
        assert list(p.browsers.keys()) == ["Firefox"]


def test_pipeline_target_browser_substring() -> None:
    """Verify target_browser falls back to substring match."""
    browser_data = {"Google Chrome": {}, "Firefox": {}, "Brave Browser": {}}
    with patch(
        "atlas.backup.pipeline.browsers.grab", return_value=browser_data
    ):
        p = Pipeline(target_browser="brave")
        assert list(p.browsers.keys()) == ["Brave Browser"]


def test_pipeline_target_browser_unknown() -> None:
    """Verify target_browser sets empty browsers mapping when no match."""
    browser_data = {"Google Chrome": {}, "Firefox": {}}
    with patch(
        "atlas.backup.pipeline.browsers.grab", return_value=browser_data
    ):
        p = Pipeline(target_browser="nonexistent")
        assert p.browsers == {}


def test_pipeline_tracks_created_archives(pipeline: Pipeline) -> None:
    """Verify perform_backup populates created_archives list."""
    with patch(
        "atlas.backup.pipeline.archive.compress",
        return_value=Path("/tmp/Chrome.zip"),
    ):
        result = pipeline.perform_backup({"Chrome": ["/p1"]})
        assert result is True
        assert pipeline.created_archives == [Path("/tmp/Chrome.zip")]


def test_progress_tracker_emits_rate_limited_monotonic() -> None:
    """Verify _ProgressTracker emits monotonically and rate-limits."""
    emitted = []
    tracker = _ProgressTracker(
        total_bytes=1000,
        emit_fn=lambda cur, tot: emitted.append((cur, tot)),
        interval=0.1,
    )

    cb = tracker.make_chunk_callback()
    assert cb is not None

    # First chunk: 200 bytes -> 20%
    cb(200)
    assert emitted == [(20, 100)]

    # Immediate second chunk: rate limited (time has not elapsed)
    cb(100)
    assert len(emitted) == 1

    # Simulate time elapsed
    tracker.last_emit_time -= 0.2
    cb(300)  # total 600 bytes -> 60%
    assert emitted[-1] == (60, 100)

    # Monotonicity: smaller or same percent does not emit
    tracker.last_emit_time -= 0.2
    cb(0)
    assert len(emitted) == 2


def test_progress_tracker_caps_at_99() -> None:
    """Verify _ProgressTracker caps intermediate progress at 99%."""
    emitted = []
    tracker = _ProgressTracker(
        total_bytes=100,
        emit_fn=lambda cur, tot: emitted.append((cur, tot)),
        interval=0.0,
    )
    cb = tracker.make_chunk_callback()
    assert cb is not None
    cb(200)  # Exceeds total
    assert emitted == [(99, 100)]


def test_progress_tracker_zero_total_bytes() -> None:
    """Verify _ProgressTracker returns None callback when total_bytes <= 0."""
    tracker = _ProgressTracker(
        total_bytes=0,
        emit_fn=lambda c, t: None,
    )
    assert tracker.make_chunk_callback() is None


def test_progress_tracker_multi_browser_accumulation() -> None:
    """Verify _ProgressTracker accumulates bytes across multiple browsers."""
    emitted = []
    tracker = _ProgressTracker(
        total_bytes=1000,
        emit_fn=lambda cur, tot: emitted.append((cur, tot)),
        interval=0.0,
    )
    cb1 = tracker.make_chunk_callback()
    assert cb1 is not None
    cb1(300)  # 30%
    prog1 = tracker.on_browser_finished(1, 2)
    assert prog1 is None  # Already at 30%, does not regress

    cb2 = tracker.make_chunk_callback()
    assert cb2 is not None
    cb2(400)  # 300 + 400 = 70%
    assert emitted[-1] == (70, 100)
    prog2 = tracker.on_browser_finished(2, 2)
    assert prog2 == (2, 2)


def test_progress_tracker_on_browser_finished_no_total_bytes() -> None:
    """Verify on_browser_finished returns (completed, total) when <= 0."""
    tracker = _ProgressTracker(
        total_bytes=0,
        emit_fn=lambda c, t: None,
    )
    assert tracker.on_browser_finished(1, 3) == (1, 3)


def test_cancel_during_final_archive_returns_cancelled() -> None:
    """Verify cancellation during final archive returns CANCELLED."""
    p = Pipeline()

    def fake_compress(*args: object, **kwargs: object) -> None:
        p.cancel()
        return None

    with patch(
        "atlas.backup.pipeline.archive.compress", side_effect=fake_compress
    ), patch.object(
        p, "scan_profiles", return_value={"Firefox": ["/dummy/path"]}
    ), patch.object(
        p, "estimate_size", return_value=100
    ), patch.object(
        p, "_verify_disk_space", return_value=True
    ):
        result = p.run()
        assert result == PipelineResult.CANCELLED
        assert p.created_archives == []


def test_perform_backup_skips_empty_browser_archive(
    pipeline: Pipeline,
) -> None:
    """Empty matched browser dirs are skipped when another archive builds."""

    def compress_side_effect(
        paths: list, zip_name: str, **kwargs: object
    ) -> Path:
        if "IE" in zip_name:
            raise FileNotFoundError("No files to compress after scanning.")
        return Path("/tmp/Firefox.zip")

    with patch(
        "atlas.backup.pipeline.archive.compress",
        side_effect=compress_side_effect,
    ):
        ok = pipeline.perform_backup({"IE": ["/empty"], "Firefox": ["/ff"]})

    assert ok is True
    assert pipeline.created_archives == [Path("/tmp/Firefox.zip")]


def test_run_returns_no_browsers_found_when_all_matched_empty(
    pipeline: Pipeline,
) -> None:
    """Return NO_BROWSERS_FOUND if every matched folder had zero files."""
    with patch.object(
        pipeline, "scan_profiles", return_value={"IE": ["/empty"]}
    ), patch.object(
        pipeline, "estimate_size", return_value=0
    ), patch.object(
        pipeline, "_verify_disk_space", return_value=True
    ), patch(
        "atlas.backup.pipeline.archive.compress",
        side_effect=FileNotFoundError("No files to compress after scanning."),
    ):
        result = pipeline.run()

    assert result == PipelineResult.NO_BROWSERS_FOUND
    assert pipeline.created_archives == []


# =============================================================================
# TEST EXECUTION
# =============================================================================

if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
