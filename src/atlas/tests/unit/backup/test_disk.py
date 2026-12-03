"""Atlas | Tests | Backup | Filesystem Utilities.

Unit tests for backup/disk.py.
Covers storage-full classification, safe file deletion, and ZIP path fixes.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import errno
import sys
from pathlib import Path

import pytest

from atlas.backup import disk

# =============================================================================
# TESTS — Disk-full classification
# =============================================================================


def test_is_disk_full_detects_enospc() -> None:
    """Verify ENOSPC is recognized as exhausted storage."""
    assert disk.is_disk_full(OSError(errno.ENOSPC, "No space left")) is True


def test_is_disk_full_detects_winerror_variants() -> None:
    """Verify Windows disk-full WinError codes 112 and 39 are matched."""
    for code in (disk.WINERROR_DISK_FULL, disk.WINERROR_HANDLE_DISK_FULL):
        err = OSError(0, "Disk full")
        err.winerror = code
        assert disk.is_disk_full(err) is True


def test_is_disk_full_ignores_unrelated_errors() -> None:
    """Verify non-storage OSErrors return False."""
    assert disk.is_disk_full(OSError(errno.EACCES, "Denied")) is False


# =============================================================================
# TESTS — Safe unlink
# =============================================================================


def test_safe_unlink_deletes_existing_file(tmp_path: Path) -> None:
    """Verify that safe_unlink deletes an existing file."""
    f = tmp_path / "file.txt"
    f.write_text("data")
    disk.safe_unlink(f)
    assert not f.exists()


def test_safe_unlink_does_not_raise_on_missing_file(tmp_path: Path) -> None:
    """Verify that safe_unlink does not raise on missing files."""
    disk.safe_unlink(tmp_path / "ghost.txt")


# =============================================================================
# TESTS — Relative path
# =============================================================================


@pytest.fixture
def zipped_file(tmp_path: Path) -> tuple:
    """Return a (file, base) pair ready for relative_zip_path tests."""
    base = tmp_path / "source"
    base.mkdir()
    f = base / "sub" / "file.txt"
    f.parent.mkdir()
    f.write_text("data")
    return f, base


def test_relative_zip_path(zipped_file: tuple) -> None:
    """Verify forward slashes, base prefix, and lack of NUL bytes."""
    f, base = zipped_file
    result = disk.relative_zip_path(f, base)
    assert "/" in result
    assert "\\" not in result
    assert result.startswith("source/")
    assert "\x00" not in result


# =============================================================================
# TEST EXECUTION
# =============================================================================

if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
