"""Atlas | Tests | Backup | Attribute Management.

Unit tests for backup/attribute.py.
Covers ZIP metadata, timestamp clamping, and permission handling.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import sys
import zipfile
from pathlib import Path

import pytest

from atlas.backup import attribute

# =============================================================================
# FIXTURES
# =============================================================================


@pytest.fixture
def sample_file(tmp_path: Path) -> Path:
    """Provide a simple text file for attribute tests."""
    f = tmp_path / "file.txt"
    f.write_text("content")
    return f


# =============================================================================
# TESTS — Safe zipinfo date
# =============================================================================


def test_safe_zipinfo_date_returns_tuple(sample_file: Path) -> None:
    """Verify that safe_zipinfo_date returns a 6-element tuple."""
    result = attribute.safe_zipinfo_date(sample_file)
    assert isinstance(result, tuple)
    assert len(result) == 6


def test_safe_zipinfo_date_year_clamped_to_1980(
    sample_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify that safe_zipinfo_date clamps years to 1980 or later."""
    from datetime import datetime

    monkeypatch.setattr(
        attribute,
        "datetime",
        type(
            "dt",
            (),
            {"fromtimestamp": staticmethod(lambda _: datetime(1970, 1, 1))},
        ),
    )
    result = attribute.safe_zipinfo_date(sample_file)
    assert result[0] == 1980


def test_safe_zipinfo_date_missing_file() -> None:
    """Verify fallback tuple for missing files."""
    result = attribute.safe_zipinfo_date(Path("/nonexistent/path/file.txt"))
    assert result == (1980, 1, 1, 0, 0, 0)


def test_safe_zipinfo_date_extreme_timestamp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify OverflowError/ValueError timestamps fall back cleanly."""
    target = tmp_path / "weird.txt"
    target.write_text("x", encoding="utf-8")
    expected = (1980, 1, 1, 0, 0, 0)
    assert attribute.safe_zipinfo_date(target, mtime=1e20) == expected
    assert attribute.safe_zipinfo_date(target, mtime=float("inf")) == expected

    def raise_value_error(_ts: float) -> object:
        raise ValueError("out of range")

    monkeypatch.setattr(
        attribute,
        "datetime",
        type("dt", (), {"fromtimestamp": staticmethod(raise_value_error)}),
    )
    assert attribute.safe_zipinfo_date(target, mtime=100.0) == expected


# =============================================================================
# =============================================================================
# TESTS — Set file permissions
# =============================================================================


def test_set_file_permissions_returns_int() -> None:
    """Verify that an integer is returned."""
    assert isinstance(attribute.set_file_permissions(0o644), int)


def test_set_file_permissions_shifts_mode() -> None:
    """Verify POSIX mode bits are shifted into ZIP external_attr."""
    assert attribute.set_file_permissions(0o755) == (0o755 << 16)
    assert attribute.set_file_permissions(0o644) == (0o644 << 16)


# =============================================================================
# TESTS — Create zip info
# =============================================================================


def test_create_zip_info_returns_zipinfo(sample_file: Path) -> None:
    """Verify that a ZipInfo object is returned."""
    assert isinstance(attribute.create_zip_info(sample_file), zipfile.ZipInfo)


def test_create_zip_info_sets_date_time(sample_file: Path) -> None:
    """Verify that the date_time tuple is populated."""
    zi = attribute.create_zip_info(sample_file)
    assert zi.date_time[0] >= 1980


def test_create_zip_info_missing_file() -> None:
    """Verify fallback attributes for missing files."""
    zi = attribute.create_zip_info(Path("/no/such/file.txt"))
    assert isinstance(zi, zipfile.ZipInfo)
    assert zi.external_attr == 0o600 << 16


def test_create_zip_info_sets_compress_deflated(sample_file: Path) -> None:
    """Verify that compress_type is explicitly set to ZIP_DEFLATED."""
    zi = attribute.create_zip_info(sample_file)
    assert zi.compress_type == zipfile.ZIP_DEFLATED


def test_create_zip_info_sets_file_size(sample_file: Path) -> None:
    """Verify file_size is populated so ZipFile enables ZIP64 above 2 GiB."""
    zi = attribute.create_zip_info(sample_file)
    assert zi.file_size == sample_file.stat().st_size


def test_create_zip_info_reuses_provided_stat_result(
    sample_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify pre-fetched stat_result avoids extra filesystem stat calls."""
    st = sample_file.lstat()

    def unexpected_lstat(self: Path) -> object:
        raise AssertionError("lstat should not run when stat_result is given")

    monkeypatch.setattr(Path, "lstat", unexpected_lstat)
    zi = attribute.create_zip_info(sample_file, stat_result=st)
    assert zi.date_time[0] >= 1980
    assert zi.compress_type == zipfile.ZIP_DEFLATED


def test_create_zip_info_does_not_follow_symlinks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify create_zip_info inspects the entry via lstat, not stat()."""
    target = tmp_path / "file.txt"
    target.write_text("data", encoding="utf-8")
    called = []
    real_lstat = Path.lstat
    real_stat = Path.stat

    def spy_lstat(self: Path):
        called.append(self)
        return real_lstat(self)

    def forbidden_stat(
        self: Path, *args: object, **kwargs: object
    ) -> object:
        # Python 3.12+ implements Path.lstat() via stat(follow_symlinks=False).
        if self == target and kwargs.get("follow_symlinks", True):
            raise AssertionError(
                "create_zip_info must use lstat(), not stat()"
            )
        return real_stat(self, *args, **kwargs)

    monkeypatch.setattr(Path, "lstat", spy_lstat)
    monkeypatch.setattr(Path, "stat", forbidden_stat)
    attribute.create_zip_info(target)
    assert called == [target]


# =============================================================================
# TEST EXECUTION
# =============================================================================

if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
