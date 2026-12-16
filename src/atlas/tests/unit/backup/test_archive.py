"""Unit tests for archive management in atlas.backup.archive.

Covers ZIP creation, file scanning, blacklist enforcement, and path
normalization.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import errno
import os
import stat
import sys
import zipfile
from pathlib import Path
from typing import List
from unittest.mock import patch

import pytest

import atlas.backup.filter as backup_filter
from atlas.backup import archive

# =============================================================================
# FIXTURES
# =============================================================================


@pytest.fixture
def temp_output_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Provide an isolated ZIP output directory patched into the archive."""
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    monkeypatch.setattr(archive, "ZIP_OUTPUT_DIR", output_dir)
    return output_dir


@pytest.fixture
def mock_blacklist(monkeypatch: pytest.MonkeyPatch) -> None:
    """Patch the blacklist globals to known test values."""
    monkeypatch.setattr(backup_filter, "SKIP_FOLDERS", {"__pycache__"})
    monkeypatch.setattr(backup_filter, "SKIP_FILE_EXTENSION", {".log"})


# =============================================================================
# HELPERS
# =============================================================================


def create_files(base: Path, names: List[str]) -> None:
    """Create simple text files under *base* for testing.

    Args:
        base: The root directory in which to create the files.
        names: An iterable of relative path strings to create.

    """
    for name in names:
        file_path = base / name
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text("content")


def _windows_disk_full_error() -> OSError:
    """Create a Windows disk-full error that works on every test host."""
    error = OSError(0, "The disk is full")
    error.winerror = 39
    return error


# =============================================================================
# TESTS — Relative path
# =============================================================================


def test_relative_zip_path_uses_forward_slashes(tmp_path: Path) -> None:
    """Verify that relative_zip_path uses forward slashes."""
    base = tmp_path / "source"
    base.mkdir()
    file_path = base / "subdir" / "file.txt"
    file_path.parent.mkdir()
    file_path.write_text("data")

    result = archive.relative_zip_path(file_path, base)

    assert "/" in result
    assert "\\" not in result
    assert result.startswith("source/")


# =============================================================================
# TESTS — Scan files
# =============================================================================


def test_scan_files_respects_blacklist(
    tmp_path: Path, mock_blacklist: None
) -> None:
    """Verify that scan_files excludes blacklisted items."""
    source = tmp_path / "source"
    source.mkdir()

    create_files(
        source,
        [
            "valid.txt",
            "skip.log",
            "__pycache__/ignored.pyc",
        ],
    )

    results = list(archive.scan_files([source]))
    names = [f.name for _, f in results]

    assert "valid.txt" in names
    assert "skip.log" not in names
    assert "ignored.pyc" not in names


# =============================================================================
# TESTS — Compress
# =============================================================================


def test_compress_creates_zip(
    tmp_path: Path, temp_output_dir: Path, mock_blacklist: None
) -> None:
    """Compress should produce a ZIP containing all scanned source files."""
    source = tmp_path / "source"
    source.mkdir()
    create_files(source, ["file1.txt", "file2.txt"])

    result = archive.compress(source, "test.zip")

    assert result is not None
    assert result.exists()

    with zipfile.ZipFile(result, "r") as zf:
        assert len(zf.namelist()) == 2


def test_compress_renames_only_colliding_source_directories(
    tmp_path: Path, temp_output_dir: Path, mock_blacklist: None
) -> None:
    """Keep source names unless another source uses the same archive root."""
    first_profile = tmp_path / "first" / "profile-data"
    second_profile = tmp_path / "second" / "profile-data"
    distinct_source = tmp_path / "third" / "cache-data"

    for source, content in (
        (first_profile, "first"),
        (second_profile, "second"),
        (distinct_source, "cache"),
    ):
        source.mkdir(parents=True)
        (source / "Local State").write_text(content)

    result = archive.compress(
        [first_profile, second_profile, distinct_source], "test.zip"
    )

    assert result is not None
    with zipfile.ZipFile(result, "r") as zf:
        assert sorted(zf.namelist()) == [
            "cache-data/Local State",
            "profile-data(1)/Local State",
            "profile-data/Local State",
        ]
        assert zf.read("profile-data/Local State") == b"first"
        assert zf.read("profile-data(1)/Local State") == b"second"


def test_compress_deduplicates_identical_source_paths(
    tmp_path: Path, temp_output_dir: Path, mock_blacklist: None
) -> None:
    """Do not archive the same discovered source twice."""
    source = tmp_path / "profile-data"
    source.mkdir()
    (source / "Local State").write_text("profile")

    result = archive.compress([source, source], "test.zip")

    assert result is not None
    with zipfile.ZipFile(result, "r") as zf:
        assert zf.namelist() == ["profile-data/Local State"]


def test_compress_rejects_invalid_input(temp_output_dir: Path) -> None:
    """Compress should return None when given a non-Path source argument."""
    result = archive.compress(12345, "test.zip")
    assert result is None


def test_resolve_output_zip_path_stays_within_output_dir(
    temp_output_dir: Path,
) -> None:
    """Resolve a normal ZIP path inside the configured output directory."""
    result = archive._resolve_output_zip_path("test.zip")
    assert result == temp_output_dir.resolve() / "test.zip"


def test_resolve_output_zip_path_rejects_parent_traversal(
    temp_output_dir: Path,
) -> None:
    """Reject ZIP paths that escape the configured output directory."""
    with pytest.raises(ValueError):
        archive._resolve_output_zip_path("../escape.zip")


def test_write_zip_cleans_temp_file_when_cancelled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Delete the temporary ZIP file when cancellation occurs mid-write."""
    source = tmp_path / "source"
    source.mkdir()
    create_files(source, ["file1.txt", "file2.txt"])

    files = [
        (source, source / "file1.txt"),
        (source, source / "file2.txt"),
    ]
    zip_path = tmp_path / "archive.zip"
    temp_zip_path = zip_path.with_suffix(".zip.tmp")
    callback_count = {"value": 0}

    def cancel_callback() -> bool:
        """Cancel on the second loop-level cancellation check."""
        callback_count["value"] += 1
        return callback_count["value"] > 1

    def write_stub(
        zip_file: zipfile.ZipFile,
        file_path: Path,
        zip_info: zipfile.ZipInfo,
        cancel_callback=None,
    ) -> bool:
        """Write a small entry without consulting cancellation."""
        del file_path
        del cancel_callback
        zip_file.writestr(zip_info, "content")
        return True

    monkeypatch.setattr(archive, "_write_file_to_zip", write_stub)

    archive.write_zip(files, zip_path, cancel_callback)

    assert not temp_zip_path.exists()
    assert not zip_path.exists()


def test_write_zip_raises_on_file_write_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Abort the archive when _write_file_to_zip raises unexpectedly."""
    source = tmp_path / "source"
    source.mkdir()
    create_files(source, ["file1.txt"])

    files = [(source, source / "file1.txt")]
    zip_path = tmp_path / "archive.zip"
    temp_zip_path = zip_path.with_suffix(".zip.tmp")

    def fatal_write(*args: object) -> bool:
        raise RuntimeError("simulated unexpected write failure")

    monkeypatch.setattr(archive, "_write_file_to_zip", fatal_write)

    with pytest.raises(RuntimeError):
        archive.write_zip(files, zip_path)

    assert not temp_zip_path.exists()
    assert not zip_path.exists()


def test_compress_returns_none_when_no_files(
    tmp_path: Path,
    temp_output_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Compress should return None when scan_files yields no files."""
    source = tmp_path / "source"
    source.mkdir()
    monkeypatch.setattr(archive, "scan_files", lambda x, y=None: [])
    result = archive.compress(source, "test.zip")
    assert result is None


def test_compress_returns_none_when_write_zip_fails(
    tmp_path: Path,
    temp_output_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Compress should return None when _write_file_to_zip raises."""
    source = tmp_path / "source"
    source.mkdir()
    create_files(source, ["file1.txt"])

    def fatal_write(*args: object) -> bool:
        raise RuntimeError("simulated unexpected write failure")

    monkeypatch.setattr(archive, "_write_file_to_zip", fatal_write)

    result = archive.compress(source, "test.zip")

    assert result is None
    assert not (temp_output_dir / "test.zip").exists()


def test_compress_zip_contains_actual_content(
    tmp_path: Path,
    temp_output_dir: Path,
    mock_blacklist: None,
) -> None:
    """Compress should faithfully store file contents inside the ZIP."""
    source = tmp_path / "source"
    source.mkdir()

    file_path = source / "hello.txt"
    file_path.write_text("atlas")

    result = archive.compress(source, "test.zip")

    with zipfile.ZipFile(result, "r") as zf:
        data = zf.read(next(iter(zf.namelist()))).decode("utf-8")
        assert data == "atlas"


def test_compress_rejects_zip_name_that_escapes_output_dir(
    tmp_path: Path, temp_output_dir: Path, mock_blacklist: None
) -> None:
    """Return None when the ZIP name would escape the output directory."""
    source = tmp_path / "source"
    source.mkdir()
    create_files(source, ["file1.txt"])

    result = archive.compress(source, "../escape.zip")

    assert result is None
    assert not (tmp_path / "escape.zip").exists()


# =============================================================================
# TESTS — Output Directory Management
# =============================================================================


def test_get_zip_output_dir_default(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Verify get_zip_output_dir resolves <Downloads>/Backup by default."""
    downloads = tmp_path / "Downloads"
    monkeypatch.setattr(archive, "ZIP_OUTPUT_DIR", None)
    monkeypatch.setattr(archive, "get_downloads_dir", lambda: downloads)

    out_dir = archive.get_zip_output_dir()

    assert out_dir == downloads / "Backup"
    assert out_dir.is_dir()


def test_set_zip_output_dir_custom_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Verify set_zip_output_dir sets and creates custom directory."""
    custom_dir = tmp_path / "custom_backups"
    assert not custom_dir.exists()

    result = archive.set_zip_output_dir(custom_dir)

    assert result == custom_dir.resolve()
    assert result.is_dir()
    assert archive.get_zip_output_dir() == custom_dir.resolve()

    # Clean up
    archive.set_zip_output_dir(None)


def test_set_zip_output_dir_reset_to_default(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Verify set_zip_output_dir(None) resets to default directory."""
    downloads = tmp_path / "Downloads"
    monkeypatch.setattr(archive, "get_downloads_dir", lambda: downloads)

    archive.set_zip_output_dir(tmp_path / "custom")
    reset_dir = archive.set_zip_output_dir(None)

    assert reset_dir == downloads / "Backup"


def test_set_zip_output_dir_rejects_empty_string() -> None:
    """Verify set_zip_output_dir rejects empty or whitespace paths."""
    with pytest.raises(ValueError, match="cannot be empty"):
        archive.set_zip_output_dir("")

    with pytest.raises(ValueError, match="cannot be empty"):
        archive.set_zip_output_dir("   ")


def test_set_zip_output_dir_rejects_existing_file(tmp_path: Path) -> None:
    """Verify set_zip_output_dir rejects an existing regular file."""
    file_path = tmp_path / "not_a_dir.txt"
    file_path.write_text("hello")

    with pytest.raises(NotADirectoryError):
        archive.set_zip_output_dir(file_path)


# =============================================================================
# TESTS — Archive Verification
# =============================================================================


def test_verify_archive_valid(tmp_path: Path) -> None:
    """Verify verify_archive returns True for a valid zip archive."""
    zip_path = tmp_path / "valid.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("file1.txt", "hello world")
        zf.writestr("file2.txt", "second file")

    is_valid, corrupt_name, count = archive.verify_archive(zip_path)
    assert is_valid is True
    assert corrupt_name is None
    assert count == 2


def test_verify_archive_corrupted(tmp_path: Path) -> None:
    """Verify verify_archive detects CRC mismatch in a corrupted archive."""
    zip_path = tmp_path / "corrupt.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr("entry.txt", b"AAAA" * 100)

    data = bytearray(zip_path.read_bytes())
    idx = data.find(b"AAAA")
    assert idx != -1
    data[idx: idx + 4] = b"BBBB"
    zip_path.write_bytes(data)

    is_valid, corrupt_name, count = archive.verify_archive(zip_path)
    assert is_valid is False
    assert corrupt_name == "entry.txt"
    assert count == 1


def test_verify_archive_nonexistent_file(tmp_path: Path) -> None:
    """Verify verify_archive returns False for a nonexistent file."""
    nonexistent = tmp_path / "does_not_exist.zip"
    is_valid, error, count = archive.verify_archive(nonexistent)
    assert is_valid is False
    assert error is not None


def test_compress_with_progress_callback(tmp_path: Path) -> None:
    """Verify progress_callback receives chunk bytes during compress."""
    source = tmp_path / "source"
    source.mkdir()
    create_files(source, ["sample.txt"])
    (source / "sample.txt").write_bytes(b"A" * 2048)

    chunks = []
    result = archive.compress(
        source,
        "progress_test.zip",
        progress_callback=chunks.append,
    )
    assert result is not None
    assert result.exists()
    assert sum(chunks) == 2048


def test_compress_rejects_empty_archive_when_files_fail(
    tmp_path: Path,
) -> None:
    """Verify compress returns None when all files fail to write."""
    source = tmp_path / "source"
    source.mkdir()
    create_files(source, ["locked.txt"])

    with patch.object(archive, "_write_file_to_zip", return_value=False):
        result = archive.compress(source, "empty_fail.zip")
        assert result is None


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
def test_compress_reraises_storage_exhaustion(
    tmp_path: Path, storage_error: OSError
) -> None:
    """Storage exhaustion must not become a generic archive failure."""
    source = tmp_path / "source"
    source.mkdir()
    create_files(source, ["sample.txt"])

    with patch.object(
        archive, "_write_file_to_zip", side_effect=storage_error
    ):
        with pytest.raises(OSError) as exc_info:
            archive.compress(source, "full_disk.zip")
        assert exc_info.value is storage_error


def test_compress_reraises_enospc_from_output_directory(
    tmp_path: Path,
) -> None:
    """Do not turn an output-directory ENOSPC into a generic failure."""
    source = tmp_path / "source"
    source.mkdir()
    (source / "sample.txt").write_text("content")
    disk_full = OSError(errno.ENOSPC, "No space left on device")

    with patch.object(
        archive, "_resolve_output_zip_path", side_effect=disk_full
    ):
        with pytest.raises(OSError) as exc_info:
            archive.compress(source, "full_disk.zip")

    assert exc_info.value.errno == errno.ENOSPC


def test_write_file_to_zip_midstream_error_raises(tmp_path: Path) -> None:
    """Verify that mid-stream I/O error raises rather than returning False."""
    test_file = tmp_path / "midstream.dat"
    test_file.write_bytes(b"A" * (archive.CHUNK_SIZE * 2))

    zip_path = tmp_path / "test.zip"
    zi = archive.create_zip_info(test_file)
    zi.filename = "midstream.dat"

    real_open = zipfile.ZipFile.open

    class FailingZipFile(zipfile.ZipFile):
        def open(self, *args, **kwargs):
            handle = real_open(self, *args, **kwargs)
            original_write = handle.write
            call_count = [0]

            def failing_write(data):
                call_count[0] += 1
                if call_count[0] > 1:
                    raise OSError("Mid-stream write error")
                return original_write(data)

            handle.write = failing_write
            return handle

    with FailingZipFile(zip_path, "w") as zf:
        with pytest.raises(OSError) as exc_info:
            archive._write_file_to_zip(zf, test_file, zi)
        assert "Mid-stream write error" in str(exc_info.value)


def test_write_file_to_zip_output_write_error_raises(tmp_path: Path) -> None:
    """Verify that destination write error raises instead of skipping."""
    test_file = tmp_path / "valid.txt"
    test_file.write_bytes(b"content")

    zip_path = tmp_path / "test.zip"
    zi = archive.create_zip_info(test_file)
    zi.filename = "valid.txt"

    real_open = zipfile.ZipFile.open

    class FailingWriteZipFile(zipfile.ZipFile):
        def open(self, *args, **kwargs):
            handle = real_open(self, *args, **kwargs)

            def failing_write(data):
                raise OSError(5, "I/O error on destination drive")

            handle.write = failing_write
            return handle

    with FailingWriteZipFile(zip_path, "w") as zf:
        with pytest.raises(OSError) as exc_info:
            archive._write_file_to_zip(zf, test_file, zi)
        assert "I/O error on destination drive" in str(exc_info.value)


def test_get_temp_zip_path_unique(tmp_path: Path) -> None:
    """Verify that temporary ZIP paths are unique and include PID."""
    target = tmp_path / "archive.zip"
    p1 = archive._get_temp_zip_path(target)
    p2 = archive._get_temp_zip_path(target)
    assert p1 != p2
    assert str(os.getpid()) in p1.name
    assert p1.parent == target.parent


def test_get_temp_zip_path_uses_os_random_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keep temporary-name generation independent of the uuid module."""
    target = tmp_path / "archive.zip"
    monkeypatch.setattr(
        archive.os, "urandom", lambda _: b"\x12\x34\x56\x78"
    )

    result = archive._get_temp_zip_path(target)

    assert result.name == f"archive.{os.getpid()}_12345678.zip.tmp"


@pytest.mark.parametrize(
    "file_mode",
    [
        pytest.param(stat.S_IFLNK | 0o777, id="symlink"),
        pytest.param(stat.S_IFIFO | 0o600, id="fifo"),
        pytest.param(stat.S_IFSOCK | 0o600, id="socket"),
        pytest.param(stat.S_IFCHR | 0o600, id="char-device"),
        pytest.param(stat.S_IFDIR | 0o755, id="directory"),
    ],
)
def test_write_file_to_zip_skips_non_regular_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, file_mode: int
) -> None:
    """Verify symlinks and POSIX special files are skipped before open()."""
    real_file = tmp_path / "target.txt"
    real_file.write_text("secret")

    zip_path = tmp_path / "out.zip"
    zi = archive.create_zip_info(real_file)
    zi.filename = "target.txt"

    real_lstat = os.lstat

    def fake_lstat(
        path: object, *args: object, **kwargs: object
    ) -> os.stat_result:
        st = real_lstat(path, *args, **kwargs)
        if not args and not kwargs and Path(str(path)) == real_file:
            values = list(st)
            values[stat.ST_MODE] = file_mode
            return os.stat_result(values)
        return st

    monkeypatch.setattr(archive.os, "lstat", fake_lstat)

    with zipfile.ZipFile(zip_path, "w") as zf:
        written = archive._write_file_to_zip(zf, real_file, zi)
        assert written is False


def test_write_zip_skips_special_file_swapped_after_scan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify write_zip skips a file replaced with a FIFO without hanging."""
    source = tmp_path / "profile"
    source.mkdir()
    good_file = source / "good.txt"
    good_file.write_text("safe")
    swapped_file = source / "pipe_target.txt"
    swapped_file.write_text("original")

    zip_path = tmp_path / "out.zip"
    real_lstat = os.lstat

    def fake_lstat(
        path: object, *args: object, **kwargs: object
    ) -> os.stat_result:
        st = real_lstat(path, *args, **kwargs)
        if not args and not kwargs and Path(str(path)) == swapped_file:
            values = list(st)
            values[stat.ST_MODE] = stat.S_IFIFO | 0o600
            return os.stat_result(values)
        return st

    monkeypatch.setattr(archive.os, "lstat", fake_lstat)

    archive.write_zip(
        [(source, good_file), (source, swapped_file)],
        zip_path,
    )

    with zipfile.ZipFile(zip_path, "r") as zf:
        names = [Path(info.filename).name for info in zf.infolist()]
        assert names == ["good.txt"]


def test_compress_preserves_existing_archive_on_error_or_cancel(
    tmp_path: Path,
    temp_output_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Failing or cancelled re-runs must not delete pre-existing archives."""
    source = tmp_path / "source"
    source.mkdir()
    create_files(source, ["file1.txt"])

    existing_zip = temp_output_dir / "Browser.zip"
    existing_zip.write_bytes(b"existing-backup-bytes")

    def fatal_write(*args: object) -> bool:
        raise OSError("simulated disk error")

    monkeypatch.setattr(archive, "_write_file_to_zip", fatal_write)
    assert archive.compress([source], zip_name="Browser.zip") is None
    assert existing_zip.read_bytes() == b"existing-backup-bytes"

    def cancelled_write(
        zip_file: zipfile.ZipFile,
        file_path: Path,
        zip_info: zipfile.ZipInfo,
        cancel_callback=None,
    ) -> bool:
        return False

    monkeypatch.setattr(archive, "_write_file_to_zip", cancelled_write)
    assert (
        archive.compress(
            [source], zip_name="Browser.zip", cancel_callback=lambda: True
        )
        is None
    )
    assert existing_zip.read_bytes() == b"existing-backup-bytes"


def test_write_file_to_zip_forces_zip64_above_2gb_threshold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Files with file_size > 2 GiB must open ZIP members with force_zip64."""
    src = tmp_path / "huge_stub.bin"
    src.write_bytes(b"small-test-payload")

    zi = zipfile.ZipInfo("huge_stub.bin")
    zi.compress_type = zipfile.ZIP_DEFLATED
    zi.file_size = 3 * 1024**3  # > zipfile.ZIP64_LIMIT (2 GiB - 1)

    zip_path = tmp_path / "zip64.zip"
    captured_force_zip64 = []
    with zipfile.ZipFile(zip_path, "w", allowZip64=True) as zf:
        real_open = zf.open

        def spy_open(name, mode="r", pwd=None, *, force_zip64=False):
            captured_force_zip64.append(force_zip64)
            return real_open(name, mode, pwd=pwd, force_zip64=force_zip64)

        monkeypatch.setattr(zf, "open", spy_open)
        assert archive._write_file_to_zip(zf, src, zi) is True

    assert captured_force_zip64 == [True]


# =============================================================================
# TEST EXECUTION
# =============================================================================

if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
