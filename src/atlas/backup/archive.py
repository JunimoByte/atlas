"""Atlas | Archive Management.

ZIP archive creation and compression utilities for Atlas.
Handles safe compression of browser profile directories with error handling.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import itertools
import logging
import os
import stat
import zipfile
from datetime import datetime
from pathlib import Path
from typing import (
    BinaryIO,
    Callable,
    Dict,
    Iterable,
    Optional,
    Tuple,
    Union,
)

from atlas.backup.attribute import create_zip_info
from atlas.backup.disk import is_disk_full, relative_zip_path, safe_unlink
from atlas.backup.filter import scan_files
from atlas.lib.directories import get_downloads_dir
from atlas.lib.system import is_junction

# =============================================================================
# LOGGING
# =============================================================================

LOGGER = logging.getLogger(__name__)

# =============================================================================
# CONSTANTS
# =============================================================================

CHUNK_SIZE = 1024 * 1024
ATLAS_SUBDIR = "Backup"
ZIP_OUTPUT_DIR = None  # type: Optional[Path]

# =============================================================================
# FUNCTIONS
# =============================================================================


def _get_default_output_dir() -> Path:
    """Return the default output directory inside Downloads.

    The path is ``<Downloads>/Backup`` where ``<Downloads>``
    is resolved by :func:`get_downloads_dir`.

    Returns:
        Path: Absolute path to the default output directory.

    """
    return get_downloads_dir() / ATLAS_SUBDIR


def get_zip_output_dir() -> Path:
    """Return the resolved ZIP output directory.

    The directory is lazily initialised on the first call
    and created if it does not already exist.

    Returns:
        Path: Absolute path to the ZIP output directory.

    """
    global ZIP_OUTPUT_DIR  # noqa: WPS420

    if ZIP_OUTPUT_DIR is None:
        ZIP_OUTPUT_DIR = _get_default_output_dir()

    output_dir = ZIP_OUTPUT_DIR.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir


def set_zip_output_dir(path: Optional[Union[str, Path]] = None) -> Path:
    """Override or reset the ZIP archive output directory.

    Args:
        path: Optional custom destination directory. If None, resets to
            the default ``<Downloads>/Backup`` location.

    Returns:
        Path: The resolved, validated output directory path.

    Raises:
        ValueError: If path is an empty string or invalid.
        NotADirectoryError: If path points to an existing regular file.
        OSError: If directory creation fails.

    """
    global ZIP_OUTPUT_DIR  # noqa: WPS420

    if path is None:
        ZIP_OUTPUT_DIR = None
        return get_zip_output_dir()

    if isinstance(path, str) and not path.strip():
        raise ValueError("Output directory path cannot be empty.")

    resolved = Path(path).resolve()
    if resolved.is_file():
        raise NotADirectoryError(
            f"Output path is an existing file: {resolved}"
        )

    resolved.mkdir(parents=True, exist_ok=True)
    ZIP_OUTPUT_DIR = resolved
    return ZIP_OUTPUT_DIR


def generate_zip_name() -> str:
    """Generate a timestamped zip filename."""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    return "Unknown_{}.zip".format(timestamp)


def _is_within_output_dir(path: Path, output_dir: Path) -> bool:
    """Return True if a resolved path stays within the output directory.

    Args:
        path: Resolved candidate archive path.
        output_dir: Resolved output directory path.

    Returns:
        bool: True if path is contained within output_dir.

    """
    try:
        path.relative_to(output_dir)
        return True
    except ValueError:
        return False


def _resolve_output_zip_path(zip_name: str) -> Path:
    """Resolve and validate the final ZIP output path.

    Ensure the final archive path remains within the configured output
    directory, even if the provided ZIP name contains traversal elements
    or an absolute path.

    Args:
        zip_name: Requested ZIP file name.

    Returns:
        Path: Validated absolute path for the ZIP archive.

    Raises:
        ValueError: If the resolved path escapes the output directory.

    """
    output_dir = get_zip_output_dir()
    zip_path = (output_dir / zip_name).resolve()

    if not _is_within_output_dir(zip_path, output_dir):
        raise ValueError(
            "ZIP path escapes the output directory: {}".format(zip_name)
        )

    return zip_path


def _read_source_chunk(
    read: Callable[[int], bytes],
    file_path: Path,
    bytes_written: int,
) -> Optional[bytes]:
    """Read a source chunk, raising on disk-full or mid-stream I/O errors."""
    try:
        return read(CHUNK_SIZE)
    except OSError as error:
        if is_disk_full(error):
            LOGGER.error("Disk full during backup: %s", error)
            raise
        if bytes_written > 0:
            LOGGER.error(
                "I/O error mid-stream reading %s: %s",
                file_path,
                error,
            )
            raise
        LOGGER.warning(
            "Skipped reading (file in use): %s - %s",
            file_path,
            error,
        )
        return None


def _stream_file_to_zip_entry(
    src_file: BinaryIO,
    dest_file: BinaryIO,
    file_path: Path,
    cancel_callback: Optional[Callable[[], bool]] = None,
    chunk_callback: Optional[Callable[[int], None]] = None,
    initial_chunk: Optional[bytes] = None,
) -> bool:
    """Stream chunks from source file to ZIP entry."""
    bytes_written = 0
    read = src_file.read
    pending_chunk = initial_chunk
    while True:
        if cancel_callback and cancel_callback():
            return False
        if pending_chunk is not None:
            chunk = pending_chunk
            pending_chunk = None
        else:
            chunk = _read_source_chunk(read, file_path, bytes_written)
            if chunk is None:
                return False

        if not chunk:
            break

        if cancel_callback and cancel_callback():
            return False

        try:
            dest_file.write(chunk)
        except OSError as error:
            LOGGER.error(
                "Target storage write failure for %s: %s",
                file_path,
                error,
            )
            raise

        bytes_written += len(chunk)
        if chunk_callback:
            chunk_callback(len(chunk))
    return True


def _lstat_regular_source_file(file_path: Path) -> Optional[os.stat_result]:
    """Return ``os.lstat`` when ``file_path`` is a non-link regular file."""
    try:
        st = os.lstat(file_path)
    except OSError as error:
        LOGGER.warning(
            "Skipped (I/O error / file in use): %s - %s",
            file_path,
            error,
        )
        return None

    if not stat.S_ISREG(st.st_mode) or is_junction(file_path):
        LOGGER.warning("Skipping non-regular file/link: %s", file_path)
        return None

    return st


def _is_regular_source_file(file_path: Path) -> bool:
    """Return True when file_path is a non-link, non-junction regular file."""
    return _lstat_regular_source_file(file_path) is not None


def _write_file_to_zip(
    zip_file: zipfile.ZipFile,
    file_path: Path,
    zip_info: zipfile.ZipInfo,
    cancel_callback: Optional[Callable[[], bool]] = None,
    chunk_callback: Optional[Callable[[int], None]] = None,
) -> bool:
    """Write a single file to the ZIP archive.

    Args:
        zip_file: Open ZipFile object.
        file_path: Path to the source file.
        zip_info: ZipInfo object for the file.
        cancel_callback: Optional cancellation check.
        chunk_callback: Optional callback receiving bytes written per chunk.

    Returns:
        bool: True if written successfully, False if cancelled or skipped
            due to an access/permission error.

    Raises:
        Exception: Re-raises any unexpected error so the caller can treat
            it as a fatal archive failure.

    """
    # Re-verify right before open(): a file swapped to a FIFO or symlink after
    # scanning would otherwise block indefinitely or dereference outside root.
    if not _is_regular_source_file(file_path):
        return False

    if cancel_callback and cancel_callback():
        return False

    try:
        src_file = file_path.open("rb")
    except OSError as error:
        LOGGER.warning(
            "Skipped (I/O error / file in use): {} - {}".format(
                file_path, error
            )
        )
        return False

    try:
        with src_file:
            # Read the first chunk before creating the ZIP entry so locked
            # files never leave behind a committed 0-byte archive member.
            first_chunk = _read_source_chunk(src_file.read, file_path, 0)
            if first_chunk is None:
                return False

            if cancel_callback and cancel_callback():
                return False

            use_zip64 = zip_info.file_size * 1.05 > zipfile.ZIP64_LIMIT
            open_ctx = (
                zip_file.open(zip_info, "w", force_zip64=True)
                if use_zip64
                else zip_file.open(zip_info, "w")
            )
            with open_ctx as dest_file:
                return _stream_file_to_zip_entry(
                    src_file,
                    dest_file,
                    file_path,
                    cancel_callback,
                    chunk_callback,
                    initial_chunk=first_chunk,
                )
    except OSError as error:
        if is_disk_full(error):
            LOGGER.error("Disk full during backup: %s", error)
            raise
        raise
    except Exception:
        raise


def _unique_sources(sources: Iterable[Path]) -> list:
    """Return existing directory sources once, preserving their order."""
    unique_sources = []
    seen_sources = set()

    for source in sources:
        resolved_source = source.resolve()
        source_key = os.path.normcase(str(resolved_source))

        if (
            resolved_source.exists()
            and resolved_source.is_dir()
            and source_key not in seen_sources
        ):
            seen_sources.add(source_key)
            unique_sources.append(resolved_source)

    return unique_sources


def _archive_root_names(sources: Iterable[Path]) -> Dict[Path, str]:
    """Assign unique top-level archive names to source directories.

    Keep each source directory's actual name where possible.  Only a source
    whose name already exists in the archive receives a ``(1)``, ``(2)``,
    and so on suffix.  This keeps arbitrary profile folder names intact while
    preventing duplicate entries from separately discovered installations.
    """
    archive_root_names = {}
    used_names = set()

    for source in sources:
        source_name = source.name
        archive_name = source_name
        suffix = 1

        while archive_name.casefold() in used_names:
            archive_name = "{}({})".format(source_name, suffix)
            suffix += 1

        archive_root_names[source] = archive_name
        used_names.add(archive_name.casefold())

    return archive_root_names


def _get_temp_zip_path(zip_path: Path) -> Path:
    """Return a unique temporary ZIP path in the same directory."""
    # Use os.urandom instead of uuid so frozen builds can keep uuid excluded.
    token = f"{os.getpid()}_{os.urandom(4).hex()}"
    return zip_path.with_name(f"{zip_path.stem}.{token}.zip.tmp")


def write_zip(  # noqa: C901
    files: Iterable[Tuple[Path, Path]],
    zip_path: Path,
    cancel_callback: Optional[Callable[[], bool]] = None,
    archive_root_names: Optional[Dict[Path, str]] = None,
    progress_callback: Optional[Callable[[int], None]] = None,
) -> None:
    """Write files to a ZIP archive safely.

    Handle large files, preserve timestamps, and set permissions.

    Args:
        files (Iterable[Tuple[Path, Path]]): Iterable of (source_root,
            file_path) pairs. The source_root is used to compute
            relative archive paths.
        zip_path (Path): Destination path for the ZIP archive.
        cancel_callback (Optional[Callable[[], bool]]): Function to
            check for cancellation.
        archive_root_names (Optional[Dict[Path, str]]): Archive directory
            name assigned to each source root.
        progress_callback (Optional[Callable[[int], None]]): Callback
            receiving chunk bytes written.

    Raises:
        RuntimeError: If a file cannot be written safely to the archive.

    """
    temp_zip_path = _get_temp_zip_path(zip_path)
    archive_created = False

    files_written = 0
    try:
        with zipfile.ZipFile(
            temp_zip_path,
            "w",
            zipfile.ZIP_DEFLATED,
            allowZip64=True,
            strict_timestamps=False,
            compresslevel=1,
        ) as zip_file:
            for base_path, file_path in files:
                if cancel_callback and cancel_callback():
                    return

                st = _lstat_regular_source_file(file_path)
                if st is None:
                    continue

                try:
                    rel_path = relative_zip_path(file_path, base_path)
                    archive_root_name = (
                        archive_root_names.get(base_path)
                        if archive_root_names
                        else None
                    )
                    if archive_root_name:
                        parts = rel_path.split("/", 1)
                        relative_file_path = (
                            parts[1] if len(parts) == 2 else rel_path
                        )
                        rel_path = "{}/{}".format(
                            archive_root_name, relative_file_path
                        )
                    zip_info = create_zip_info(file_path, stat_result=st)
                    zip_info.filename = rel_path

                    # Write file contents to ZIP.
                    # Returns False only for cancellation or access errors
                    # (both are safe to skip). Unexpected failures raise.
                    if progress_callback:
                        did_write = _write_file_to_zip(
                            zip_file,
                            file_path,
                            zip_info,
                            cancel_callback,
                            progress_callback,
                        )
                    else:
                        did_write = _write_file_to_zip(
                            zip_file,
                            file_path,
                            zip_info,
                            cancel_callback,
                        )
                    if not did_write:
                        if cancel_callback and cancel_callback():
                            return
                        continue
                    files_written += 1

                except Exception as error:
                    LOGGER.warning(
                        "Unexpected error processing {}: {}".format(
                            file_path, error
                        )
                    )
                    raise

        # Validate and finalize
        if (
            not temp_zip_path.exists()
            or files_written == 0
            or temp_zip_path.stat().st_size <= 22
        ):
            raise RuntimeError(
                "Zip creation produced an empty or missing archive"
            )

        if cancel_callback and cancel_callback():
            LOGGER.info("Compression cancelled before finalizing archive.")
            return

        os.replace(temp_zip_path, zip_path)
        archive_created = True
        LOGGER.info("Zip archive created: {}".format(zip_path))
    finally:
        if not archive_created:
            safe_unlink(temp_zip_path)


# =============================================================================
# MAIN API
# =============================================================================


def compress(  # noqa: C901
    source: Union[str, Path, list],
    zip_name: Optional[str] = None,
    cancel_callback: Optional[Callable[[], bool]] = None,
    progress_callback: Optional[Callable[[int], None]] = None,
) -> Optional[Path]:
    """Compress one or multiple directories into a ZIP archive safely.

    Args:
        source (Union[str, Path, list]): Directory path(s) to compress.
        zip_name (Optional[str]): Name of the output ZIP file.
        cancel_callback (Optional[Callable[[], bool]]): Function to
            check for cancellation.
        progress_callback (Optional[Callable[[int], None]]): Callback
            receiving chunk bytes written.

    Returns:
        Optional[Path]: Path to the created ZIP archive, or None if failed.

    """
    # Normalize sources
    if isinstance(source, (str, Path)):
        sources = [Path(source)]
    elif isinstance(source, list):
        sources = [Path(s) for s in source]
    else:
        LOGGER.error("Invalid source type. Must be path or list of paths.")
        return None

    sources = _unique_sources(sources)
    if not sources:
        LOGGER.warning("No valid source paths found. Halting.")
        raise FileNotFoundError("No valid source paths found.")

    # Handle zip filename
    if not zip_name or not isinstance(zip_name, str):
        zip_name = generate_zip_name()
        LOGGER.warning(
            "No valid zip name provided. Generated: {}".format(zip_name)
        )

    try:
        zip_path = _resolve_output_zip_path(zip_name)
    except OSError as error:
        if is_disk_full(error):
            raise
        LOGGER.error("Invalid zip output path: %s", error)
        return None
    except ValueError as error:
        LOGGER.error("Invalid zip output path: %s", error)
        return None

    try:
        valid_files_gen = scan_files(sources, cancel_callback)
        try:
            first_root, first_file = next(valid_files_gen)
        except StopIteration:
            if cancel_callback and cancel_callback():
                LOGGER.info("Compression cancelled during scanning.")
                return None
            LOGGER.warning("No files to compress after scanning.")
            raise FileNotFoundError("No files to compress after scanning.")

        valid_files = itertools.chain(
            [(first_root, first_file)], valid_files_gen
        )
        write_zip(
            valid_files,
            zip_path,
            cancel_callback,
            _archive_root_names(sources),
            progress_callback=progress_callback,
        )

        if cancel_callback and cancel_callback():
            LOGGER.info("Compression cancelled during writing.")
            return None

        return zip_path

    except FileNotFoundError:
        # Re-raise so the pipeline can gracefully skip this archive
        raise
    except OSError as error:
        if is_disk_full(error):
            raise
        LOGGER.error("Failed to create zip archive: {}".format(error))
        return None
    except Exception as error:
        LOGGER.error("Failed to create zip archive: {}".format(error))
        return None


def verify_archive(archive_path: Path) -> Tuple[bool, Optional[str], int]:
    """Verify CRC-32 checksums of all files in a ZIP archive.

    Args:
        archive_path: Path to the ZIP archive to test.

    Returns:
        Tuple[bool, Optional[str], int]: (is_valid, corrupt_entry, file_count)
    """
    try:
        with zipfile.ZipFile(archive_path, "r") as zf:
            corrupt = zf.testzip()
            count = len(zf.infolist())
            if corrupt is not None:
                return False, corrupt, count
            return True, None, count
    except Exception as err:
        return False, str(err), 0
