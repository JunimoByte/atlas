"""Atlas | Packages | Reporting.

Structured JSON output and CRC-32 archive verification helpers for CLI
automation.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# =============================================================================
# FUNCTIONS
# =============================================================================


def emit_json(data: Dict[str, Any]) -> None:
    """Print structured JSON payload to standard output."""
    print(json.dumps(data, indent=2))


def emit_json_error(status: str, message: str) -> None:
    """Print error payload in JSON format."""
    emit_json({"status": status, "message": message})


def emit_list_json(
    matches: Dict[str, List[str]],
    total_bytes: int,
    formatted_size: str,
    status: str = "success",
) -> None:
    """Format and display detected browser profiles as JSON."""
    data = {
        "status": status,
        "total_profiles": sum(len(p) for p in matches.values()),
        "total_bytes": total_bytes,
        "formatted_size": formatted_size,
        "browsers": {
            browser: sorted(paths)
            for browser, paths in sorted(matches.items())
            if paths
        },
    }
    emit_json(data)


def verify_archives(
    archives: List[Path],
    quiet: bool = False,
    silent: bool = False,
) -> Tuple[bool, Dict[Path, Tuple[bool, Optional[str], int]]]:
    """Verify integrity of created archives via CRC-32 checksums.

    Returns:
        Tuple of (all_valid, results_dict).
    """
    from atlas.backup.archive import verify_archive

    results: Dict[Path, Tuple[bool, Optional[str], int]] = {}
    all_valid = True

    for archive_path in archives:
        arc = (
            Path(archive_path)
            if not isinstance(archive_path, Path)
            else archive_path
        )
        is_valid, corrupt, count = verify_archive(arc)
        results[arc] = (is_valid, corrupt, count)
        if not is_valid:
            all_valid = False
            if not silent:
                out = sys.stderr if quiet else sys.stdout
                err_msg = corrupt or "Corrupted archive"
                print(
                    f"[Verify] {arc.name}: FAILED ({err_msg})",
                    file=out,
                )
        elif not quiet and not silent:
            print(
                f"[Verify] {arc.name}: "
                f"OK (CRC-32 verified, {count} files)"
            )

    return all_valid, results


def emit_backup_json(
    archives: List[Path],
    status: str,
    verified_results: Optional[
        Dict[Path, Tuple[bool, Optional[str], int]]
    ] = None,
) -> None:
    """Format and emit backup execution results as JSON."""
    from atlas.backup import size

    archives_data = []
    for arc in archives:
        arc_path = Path(arc) if not isinstance(arc, Path) else arc
        try:
            size_bytes = (
                arc_path.stat().st_size if arc_path.is_file() else 0
            )
        except OSError:
            size_bytes = 0
        arc_info: Dict[str, Any] = {
            "archive": str(arc_path),
            "name": arc_path.name,
            "size_bytes": size_bytes,
            "formatted_size": size.format_size(size_bytes),
        }
        if verified_results is not None:
            res = verified_results.get(arc_path) or verified_results.get(arc)
            if res is not None:
                is_valid, corrupt, count = res
                arc_info["verified"] = is_valid
                arc_info["file_count"] = count
                if not is_valid:
                    arc_info["error"] = corrupt
        archives_data.append(arc_info)

    data = {
        "status": status,
        "total_archives": len(archives_data),
        "archives": archives_data,
    }
    emit_json(data)
