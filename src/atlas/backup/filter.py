"""Atlas | Archive | Filter Management.

Handles file filtering, blacklist logic, and file validation for backups.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import logging
import os
from pathlib import Path
from typing import Callable, Generator, List, Optional, Tuple

from atlas.lib.read import load_json
from atlas.lib.system import is_junction

# =============================================================================
# LOGGING
# =============================================================================

LOGGER = logging.getLogger(__name__)

# =============================================================================
# BLACKLIST CONFIGURATION
# =============================================================================


def _parse_blacklist_config(
    data: object,
) -> Tuple[set[str], set[str], dict[str, set[str]]]:
    """Validate and normalize parsed ``blacklist.json`` configuration data."""
    if not isinstance(data, dict) or not data:
        raise ValueError("blacklist.json is missing, unreadable, or empty")
    return (
        {folder.lower() for folder in data["SKIP_FOLDERS"]},
        {ext.lower() for ext in data["SKIP_FILE_EXTENSION"]},
        {
            ext.lower(): {name.lower() for name in names}
            for ext, names in data["SKIP_FILE_WITH_EXTENSION"].items()
        },
    )


try:
    BLACKLIST_JSON = load_json("blacklist.json")
    SKIP_FOLDERS, SKIP_FILE_EXTENSION, SKIP_FILE_WITH_EXTENSION = (
        _parse_blacklist_config(BLACKLIST_JSON)
    )
except Exception as error:
    LOGGER.error("Failed to load blacklist.json: {}".format(error))
    raise RuntimeError(
        "Failed to load required blacklist configuration"
    ) from error

# =============================================================================
# CONSTANTS
# =============================================================================

MAX_FILE_SIZE = 25 * 1024**3

# =============================================================================
# FUNCTIONS
# =============================================================================


def should_skip_filename(file_name: str) -> bool:
    """Return True if a filename is excluded by extension, name, or ADS.

    Args:
        file_name (str): Base filename (not full path) to evaluate.

    Returns:
        bool: True when the file should be excluded from scanning/sizing.

    """
    _, file_ext = os.path.splitext(file_name)
    file_ext = file_ext.lower()

    if file_ext in SKIP_FILE_EXTENSION:
        return True

    if (
        file_ext in SKIP_FILE_WITH_EXTENSION
        and file_name.lower() in SKIP_FILE_WITH_EXTENSION[file_ext]
    ):
        return True

    return os.name == "nt" and ":" in file_name


def scan_files(  # noqa: C901
    source_paths: List[Path],
    cancel_callback: Optional[Callable[[], bool]] = None,
) -> Generator[Tuple[Path, Path], None, None]:
    """Walk directories and yield (source_root, file_path) pairs to compress.

    Skip blacklisted folders, blacklisted file extensions, symlinks,
    unreadable files, huge files, and Windows alternate data streams.

    Yielding the source root alongside the file path avoids downstream
    callers needing to re-resolve which source directory a file belongs to.

    Args:
        source_paths (List[Path]): List of directory paths to scan.
        cancel_callback (Optional[Callable[[], bool]]): Function to
            check for cancellation.

    Yields:
        Tuple[Path, Path]: (source_root, file_path) pairs.

    """
    for source_path in source_paths:
        root_path = Path(source_path)

        if not root_path.exists() or not root_path.is_dir():
            continue

        stack = [str(root_path)]

        while stack:
            if cancel_callback and cancel_callback():
                return

            current_dir = stack.pop()

            try:
                with os.scandir(current_dir) as entries:
                    for entry in entries:
                        if cancel_callback and cancel_callback():
                            return

                        try:
                            if entry.is_dir(follow_symlinks=False):
                                if is_junction(entry):
                                    LOGGER.debug(
                                        "Skipping junction: %s", entry.path
                                    )
                                    continue
                                if entry.name.lower() not in SKIP_FOLDERS:
                                    stack.append(entry.path)
                            elif entry.is_file(follow_symlinks=False):
                                file_name = entry.name
                                if should_skip_filename(file_name):
                                    continue

                                # Note: A TOCTOU (Time of Check, Time of Use)
                                # race condition exists here. The file size or
                                # contents could change between this stat()
                                # call and the moment the ZIP writer opens it.
                                # This is expected and acceptable for live
                                # browser profiles. The downstream
                                # _write_file_to_zip() is built to handle
                                # ordinary OSErrors safely when files change
                                # or disappear during backup.
                                stat_info = entry.stat(follow_symlinks=False)

                                if stat_info.st_size > MAX_FILE_SIZE:
                                    continue

                                yield root_path, Path(current_dir) / file_name
                        except OSError as error:
                            LOGGER.debug(
                                "Scandir entry error for %s: %s",
                                getattr(entry, "path", "<unknown>"),
                                error,
                            )
                            continue
            except OSError as error:
                LOGGER.debug("Scandir error for %s: %s", current_dir, error)
                continue
