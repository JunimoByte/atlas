"""Atlas | Tests | Backup | Filter Management.

Unit tests for backup/filter.py.
Covers blacklist, symlink exclusion, cancellation, and file scanning.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import sys
from pathlib import Path

import pytest

import atlas.backup.filter as backup_filter
from atlas.backup.filter import scan_files

# =============================================================================
# FIXTURES
# =============================================================================


@pytest.fixture(autouse=True)
def clean_blacklists(monkeypatch: pytest.MonkeyPatch) -> None:
    """Reset blacklist globals to known values before each test."""
    monkeypatch.setattr(
        backup_filter, "SKIP_FOLDERS", {"__pycache__", "skip_me"}
    )
    monkeypatch.setattr(backup_filter, "SKIP_FILE_EXTENSION", {".log", ".tmp"})
    monkeypatch.setattr(
        backup_filter,
        "SKIP_FILE_WITH_EXTENSION",
        {".db": {"Cookies", "History"}},
    )


def make_file(path: Path, content: str = "data") -> Path:
    """Create a file at *path* with the given *content*, creating parent dirs.

    Args:
        path: The full path of the file to create.
        content: The text to write into the file.

    Returns:
        The ``Path`` of the created file.

    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return path


# =============================================================================
# TESTS — basic scanning
# =============================================================================


def test_scan_files_returns_valid_files(tmp_path: Path) -> None:
    """Verify that regular, non-blacklisted files are scanned."""
    make_file(tmp_path / "profile.json")
    make_file(tmp_path / "data.txt")
    results = list(scan_files([tmp_path]))
    names = [f.name for _, f in results]
    assert "profile.json" in names
    assert "data.txt" in names


def test_scan_files_excludes_blacklisted_extension(tmp_path: Path) -> None:
    """Verify that blacklisted extensions are skipped."""
    make_file(tmp_path / "debug.log")
    make_file(tmp_path / "temp.tmp")
    results = list(scan_files([tmp_path]))
    names = [f.name for _, f in results]
    assert "debug.log" not in names
    assert "temp.tmp" not in names


def test_scan_files_excludes_blacklisted_folder(tmp_path: Path) -> None:
    """Verify that blacklisted folders are skipped."""
    make_file(tmp_path / "__pycache__" / "module.pyc")
    make_file(tmp_path / "skip_me" / "data.txt")
    make_file(tmp_path / "keep" / "profile.json")
    results = list(scan_files([tmp_path]))
    names = [f.name for _, f in results]
    assert "module.pyc" not in names
    assert "profile.json" in names


def test_scan_files_excludes_named_file_with_extension(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify that specific name + extension pairs are skipped."""
    monkeypatch.setattr(
        backup_filter,
        "SKIP_FILE_WITH_EXTENSION",
        {".db": {"cookies.db", "history.db"}},
    )
    make_file(tmp_path / "Cookies.db")  # full name in blacklist → skip
    make_file(tmp_path / "Cookies.txt")  # different extension → keep
    make_file(tmp_path / "Other.db")  # .db ext but name not in set → keep

    results = list(scan_files([tmp_path]))
    names = [f.name for _, f in results]

    assert "Cookies.db" not in names
    assert "Cookies.txt" in names
    assert "Other.db" in names


def test_scan_files_returns_empty_for_empty_directory(tmp_path: Path) -> None:
    """Verify that empty directories return no files."""
    assert list(scan_files([tmp_path])) == []


def test_scan_files_handles_multiple_sources(tmp_path: Path) -> None:
    """Verify that all source directories are scanned."""
    src_a = tmp_path / "a"
    src_b = tmp_path / "b"
    src_a.mkdir()
    src_b.mkdir()
    make_file(src_a / "file_a.txt")
    make_file(src_b / "file_b.txt")
    results = list(scan_files([src_a, src_b]))
    names = [f.name for _, f in results]
    assert "file_a.txt" in names
    assert "file_b.txt" in names


# =============================================================================
# TESTS — cancellation
# =============================================================================


def test_scan_files_respects_cancel_callback(tmp_path: Path) -> None:
    """Verify that scanning stops when cancelled."""
    make_file(tmp_path / "file.txt")
    assert list(scan_files([tmp_path], cancel_callback=lambda: True)) == []


def test_scan_files_continues_when_cancel_is_false(tmp_path: Path) -> None:
    """Verify that scanning proceeds when not cancelled."""
    make_file(tmp_path / "file.txt")
    results = list(scan_files([tmp_path], cancel_callback=lambda: False))
    assert len(results) >= 1


def test_parse_blacklist_config_rejects_empty_or_invalid() -> None:
    """Verify missing or malformed blacklist structures fail loudly."""
    with pytest.raises(ValueError, match="missing, unreadable, or empty"):
        backup_filter._parse_blacklist_config({})

    with pytest.raises(KeyError):
        backup_filter._parse_blacklist_config({"SKIP_FOLDERS": ["Cache"]})

    with pytest.raises(AttributeError):
        backup_filter._parse_blacklist_config(
            {
                "SKIP_FOLDERS": [123],
                "SKIP_FILE_EXTENSION": [],
                "SKIP_FILE_WITH_EXTENSION": {},
            }
        )


def test_filter_import_fails_on_empty_blacklist_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify missing/corrupt blacklist.json triggers RuntimeError on load."""
    import importlib.util

    monkeypatch.setattr("atlas.lib.read.load_json", lambda *_a, **_kw: {})
    spec = importlib.util.spec_from_file_location(
        "_test_filter_isolated", Path(backup_filter.__file__)
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    with pytest.raises(RuntimeError, match="blacklist configuration"):
        spec.loader.exec_module(mod)


# =============================================================================
# TEST EXECUTION
# =============================================================================

if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
