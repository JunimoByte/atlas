"""Atlas | Profile Management.

Browser profile detection and path management for Atlas.
Locates valid browser profile directories and identifies browser types.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import fnmatch
import logging
import os
import stat
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Union

from atlas.lib import browsers as browsers_list
from atlas.lib.read import load_json
from atlas.lib.system import get_os_key, normalize_os_key

# =============================================================================
# LOGGING
# =============================================================================

LOGGER = logging.getLogger(__name__)

# =============================================================================
# JSONS
# =============================================================================

try:
    PATH_TYPES = load_json("types.json")
except Exception:
    LOGGER.warning("Failed to load types.json", exc_info=True)
    PATH_TYPES = {}

# =============================================================================
# EXCEPTIONS
# =============================================================================


class ProfileScanError(RuntimeError):
    """Describe an unexpected filesystem failure during profile discovery."""


# =============================================================================
# FUNCTIONS
# =============================================================================


def _expand_path_by_type(
    path_type: str, path: str, os_name: str
) -> List[Path]:
    """Expand paths using OS-specific type bases and handle wildcards.

    Args:
        path_type: The path type key (e.g. 'APPDATA', 'HOME').
        path: The relative path to expand beneath each base.
        os_name: The capitalised OS name (e.g. 'Windows', 'Linux').

    Returns:
        A deduplicated list of resolved candidate Paths.

    """
    os_types = PATH_TYPES.get(os_name, {})
    bases = os_types.get(path_type.upper(), [])
    expanded: List[Path] = []
    seen: Set[str] = set()  # Track normalised absolute paths

    for base in bases:
        base_path = Path(os.path.expandvars(os.path.expanduser(base)))
        candidates = _expand_wildcard(base_path, Path(path))
        for p in candidates:
            try:
                resolved = str(p.resolve())
            except Exception:
                resolved = str(p.absolute())
            if resolved not in seen:
                expanded.append(p)
                seen.add(resolved)

    return expanded


# Windows NTFS junction/reparse, sharing-violation, or unready-drive errors
# that mean a candidate path is unavailable rather than a hardware I/O error.
_UNAVAILABLE_WINERRORS = frozenset(
    {
        21,    # ERROR_NOT_READY
        32,    # ERROR_SHARING_VIOLATION
        50,    # ERROR_NOT_SUPPORTED
        123,   # ERROR_INVALID_NAME
        448,   # ERROR_UNTRUSTED_MOUNT_POINT
        1920,  # ERROR_CANT_ACCESS_FILE
        1921,  # ERROR_CANT_RESOLVE_FILENAME
        4390,  # ERROR_NOT_A_REPARSE_POINT
        4391,  # ERROR_REPARSE_ATTRIBUTE_CONFLICT
        4392,  # ERROR_INVALID_REPARSE_DATA
        4393,  # ERROR_REPARSE_TAG_INVALID
    }
)


def _is_unavailable_path_error(error: OSError) -> bool:
    """Return True when *error* means a path is absent or inaccessible."""
    if isinstance(
        error, (FileNotFoundError, NotADirectoryError, PermissionError)
    ):
        return True
    return (
        os.name == "nt"
        and getattr(error, "winerror", None) in _UNAVAILABLE_WINERRORS
    )


def _path_exists(path: Path) -> bool:
    """Return whether ``path`` exists while handling expected live changes.

    Browser profiles can legitimately disappear, be locked, or be protected
    by operating-system privacy controls while Atlas is scanning.  Those
    conditions mean that the profile is unavailable for this run.  Other I/O
    failures are surfaced so the caller cannot mistake a failed scan for an
    empty browser installation.
    """
    try:
        os.stat(path)
        return True
    except OSError as error:
        if _is_unavailable_path_error(error):
            LOGGER.debug("Profile path is unavailable: %s (%s)", path, error)
            return False
        raise ProfileScanError(
            f"Could not inspect profile path {path}: {error}"
        ) from error


def _is_directory(path: Path) -> bool:
    """Check whether ``path`` is a directory while preserving I/O errors."""
    try:
        return stat.S_ISDIR(os.stat(path).st_mode)
    except OSError as error:
        if _is_unavailable_path_error(error):
            LOGGER.debug("Profile path is unavailable: %s (%s)", path, error)
            return False
        _raise_profile_scan_error(path, error)
        return False


def _raise_profile_scan_error(path: Path, error: OSError) -> None:
    """Raise a scan error for an unexpected filesystem failure."""
    raise ProfileScanError(
        f"Could not inspect profile path {path}: {error}"
    ) from error


def _validate_profile_path(
    path: Path, signature: Union[str, List[str], None, bool]
) -> Optional[str]:
    """Validate profile path contains required signature(s)."""
    try:
        if not _path_exists(path):
            return None

        resolved_base = path.resolve()

        if not _is_directory(resolved_base):
            return None

        try:
            with os.scandir(resolved_base):
                pass
        except OSError as error:
            if _is_unavailable_path_error(error):
                LOGGER.debug(
                    "Profile path is unavailable: %s (%s)",
                    resolved_base,
                    error,
                )
                return None
            _raise_profile_scan_error(resolved_base, error)

        if signature and isinstance(signature, (str, list)):
            signatures = (
                [signature] if isinstance(signature, str) else signature
            )
            if not any(
                _path_exists(resolved_base / str(sig)) for sig in signatures
            ):
                return None

        return str(resolved_base)

    except OSError as error:
        if _is_unavailable_path_error(error):
            LOGGER.debug("Profile path is unavailable: %s (%s)", path, error)
            return None
        _raise_profile_scan_error(path, error)
        return None


def _expand_wildcard(base: Path, rel_path: Path) -> List[Path]:
    """Recursively expand wildcards in each path segment."""
    # If no more segments, return base itself
    if not rel_path.parts:
        return [base] if _path_exists(base) else []

    first, *rest = rel_path.parts
    matches: List[Path] = []

    # If first segment contains wildcard
    if "*" in first or "?" in first:
        if not _path_exists(base):
            return []

        try:
            for entry in base.iterdir():
                if fnmatch.fnmatch(entry.name, first) and _is_directory(entry):
                    matches.extend(_expand_wildcard(entry, Path(*rest)))
        except OSError as error:
            if _is_unavailable_path_error(error):
                LOGGER.debug(
                    "Profile path is unavailable: %s (%s)", base, error
                )
                return []
            _raise_profile_scan_error(base, error)
    else:
        # No wildcard, just join
        next_base = base / first
        matches.extend(_expand_wildcard(next_base, Path(*rest)))

    return matches


def _collect_entry_profiles(
    entry: Dict[str, Any],
    browser_name: str,
    os_key: str,
    seen_paths: Set[str],
) -> List[str]:
    """Extract and validate profile paths for a single configuration entry."""
    if not isinstance(entry, dict):
        LOGGER.warning("Skipping non-dict entry in %s", browser_name)
        return []

    raw_path = entry.get("Path")
    signature_file = entry.get("Signature")
    path_type = entry.get("Type")

    if not raw_path or signature_file is None or not path_type:
        LOGGER.error("Incomplete data for %s: %s", browser_name, entry)
        return []

    collected: List[str] = []
    candidate_paths = _expand_path_by_type(path_type, raw_path, os_key)
    for location in candidate_paths:
        result = _validate_profile_path(location, signature_file)
        if result:
            norm_path = os.path.normcase(result)
            if norm_path not in seen_paths:
                collected.append(result)
                seen_paths.add(norm_path)
    return collected


def find_profile(
    browser_name: str,
    operating_system: str,
    browsers_data: Optional[Dict[str, Any]] = None,
) -> List[str]:
    """Locate all valid profile directories for a browser on a given OS.

    Expand paths using type definitions from types.json.

    Args:
        browser_name: Name of the browser.
        operating_system: Operating system name.
        browsers_data: Optional dictionary of browser configurations.
                       If None, loads from atlas.lib.browsers.grab().

    Returns:
        List of valid profile directory paths.

    """
    if browsers_data is None:
        browsers_data = browsers_list.grab()

    if (
        not browser_name
        or browser_name not in browsers_data
        or not operating_system
    ):
        LOGGER.warning(
            "Invalid browser or OS: %s, %s", browser_name, operating_system
        )
        return []

    browser_data = browsers_data.get(browser_name, {})
    if not isinstance(browser_data, dict):
        LOGGER.warning(
            "Malformed configuration for browser %s", browser_name
        )
        return []

    os_key = normalize_os_key(operating_system)
    os_entries = browser_data.get(os_key, [])
    if not isinstance(os_entries, list):
        return []

    valid_profiles: List[str] = []
    seen_paths: Set[str] = set()

    for entry in os_entries:
        valid_profiles.extend(
            _collect_entry_profiles(entry, browser_name, os_key, seen_paths)
        )

    return valid_profiles


def _matches_entry_path(
    entry: Dict[str, Any], os_key: str, path_lower: str
) -> bool:
    """Check if a path matches an individual browser entry."""
    if not isinstance(entry, dict):
        return False
    raw_path = entry.get("Path")
    path_type = entry.get("Type")
    signature = entry.get("Signature")

    if not raw_path or not path_type:
        return False

    candidate_paths = _expand_path_by_type(path_type, raw_path, os_key)
    for location in candidate_paths:
        resolved = _validate_profile_path(location, signature)
        if resolved and path_lower.startswith(os.path.normcase(resolved)):
            return True
    return False


def get_browser_name_from_path(
    path_str: str,
    browsers_data: Optional[Dict[str, Any]] = None,
    operating_system: Optional[str] = None,
) -> str:
    """Return the browser name for a given profile path.

    Args:
        path_str: Profile path string.
        browsers_data: Optional dictionary of browser configurations.
                       If None, loads from atlas.lib.browsers.grab().
        operating_system: OS key to restrict lookup to. Defaults to the
                          current host OS via get_os_key().

    Returns:
        Browser name if matched, else "Unknown".

    """
    if not path_str:
        LOGGER.warning("Path was null")
        return "Unknown"

    if browsers_data is None:
        browsers_data = browsers_list.grab()

    os_key = (
        normalize_os_key(operating_system)
        if operating_system
        else get_os_key()
    )
    path_lower = os.path.normcase(str(Path(path_str)))

    for name, systems in browsers_data.items():
        if not isinstance(systems, dict):
            continue
        entries = systems.get(os_key, [])
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if _matches_entry_path(entry, os_key, path_lower):
                return name

    return "Unknown"
