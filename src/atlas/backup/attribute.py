"""Atlas | Archive | Attribute Management.

Handles file metadata, timestamps, and permissions for ZIP archives.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import logging
import os
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple

# =============================================================================
# LOGGING
# =============================================================================

LOGGER = logging.getLogger(__name__)

# =============================================================================
# CONSTANTS
# =============================================================================

ZIP_MIN_YEAR = 1980
ZIP_MAX_YEAR = 2107
DEFAULT_DOS_DATE = (ZIP_MIN_YEAR, 1, 1, 0, 0, 0)
DEFAULT_UNIX_PERMISSIONS = 0o600 << 16

# =============================================================================
# FUNCTIONS
# =============================================================================


def safe_zipinfo_date(
    file_path: Path, mtime: Optional[float] = None
) -> Tuple[int, int, int, int, int, int]:
    """Return a safe datetime tuple for ZIP (year >= 1980).

    Args:
        file_path (Path): Path to the file.
        mtime (Optional[float]): Pre-fetched modification timestamp.
            If None, lstat() is called to obtain it without following
            symlinks.

    Returns:
        Tuple[int, int, int, int, int, int]: Date tuple (Y, M, D, h, m, s).

    """
    try:
        if mtime is None:
            mtime = file_path.lstat().st_mtime
        dt = datetime.fromtimestamp(max(0.0, mtime))
        year = max(ZIP_MIN_YEAR, min(dt.year, ZIP_MAX_YEAR))
        return (
            year,
            dt.month,
            dt.day,
            dt.hour,
            dt.minute,
            dt.second,
        )
    except (OSError, ValueError, OverflowError) as error:
        LOGGER.debug(
            "Failed to get file date for {}: {}".format(file_path, error)
        )
        return DEFAULT_DOS_DATE


def set_file_permissions(st_mode: int) -> int:
    """Return external_attr for ZIP archives from file mode bits."""
    return st_mode << 16


def create_zip_info(
    file_path: Path, stat_result: Optional[os.stat_result] = None
) -> zipfile.ZipInfo:
    """Create a ZipInfo object with metadata from the file.

    Args:
        file_path (Path): File to create ZipInfo for.
        stat_result (Optional[os.stat_result]): Optional pre-fetched
            ``lstat`` result to avoid redundant metadata lookups or
            following symlinks.

    Returns:
        zipfile.ZipInfo: Configured ZipInfo object.

    """
    zi = zipfile.ZipInfo()
    zi.compress_type = zipfile.ZIP_DEFLATED
    try:
        # Use lstat(), never stat(), so symlinks are never dereferenced.
        st = stat_result if stat_result is not None else file_path.lstat()
        zi.file_size = st.st_size
        zi.date_time = safe_zipinfo_date(file_path, st.st_mtime)
        zi.external_attr = set_file_permissions(st.st_mode)
    except OSError as error:
        LOGGER.debug(
            "Failed to set file attributes for {}: {}".format(file_path, error)
        )
        zi.external_attr = DEFAULT_UNIX_PERMISSIONS
    return zi
