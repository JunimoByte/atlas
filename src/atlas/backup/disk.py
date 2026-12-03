"""Atlas | Archive | Filesystem Utilities.

Filesystem helpers for archive operations.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import errno
import logging
import os
from pathlib import Path

# =============================================================================
# LOGGING
# =============================================================================

LOGGER = logging.getLogger(__name__)

# =============================================================================
# CONSTANTS
# =============================================================================

WINERROR_DISK_FULL = 112
WINERROR_HANDLE_DISK_FULL = 39
STORAGE_EXHAUSTED_ERRNOS = {errno.ENOSPC}

if hasattr(errno, "EDQUOT"):
    STORAGE_EXHAUSTED_ERRNOS.add(errno.EDQUOT)

# =============================================================================
# FUNCTIONS
# =============================================================================


def is_disk_full(error: OSError) -> bool:
    """Return True for exhausted storage or an exhausted disk quota."""
    return bool(
        error.errno in STORAGE_EXHAUSTED_ERRNOS
        or getattr(error, "winerror", None)
        in (WINERROR_DISK_FULL, WINERROR_HANDLE_DISK_FULL)
    )


def safe_unlink(path: Path) -> None:
    """Safely delete a file, suppressing errors.

    Args:
        path (Path): Path to the file to delete.

    """
    try:
        path.unlink(missing_ok=True)
    except OSError as error:
        LOGGER.warning("Failed to delete {}: {}".format(path, error))


def relative_zip_path(file_path: Path, base_path: Path) -> str:
    """Return a relative path for ZIP entries, safe for NUL bytes.

    Args:
        file_path (Path): Path to the file.
        base_path (Path): Base directory path.

    Returns:
        str: Sanitized relative path string.

    """
    rel_path = "{}/{}".format(base_path.name, file_path.relative_to(base_path))
    rel_path = rel_path.replace(os.sep, "/")
    rel_path = rel_path.replace("\x00", "_")
    return rel_path
