"""Atlas | Packages | Terminal.

Interactive terminal formatting, progress callbacks, and console output
helpers for headless CLI execution.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import sys
from typing import Dict, List, Optional, Set

from atlas.backup.pipeline import PipelineResult

# =============================================================================
# STATE
# =============================================================================

LOGGED_MILESTONES: Set[int] = set()

# =============================================================================
# FUNCTIONS
# =============================================================================


def is_atty() -> bool:
    """Return True if sys.stdout is an active TTY stream."""
    return bool(
        sys.stdout
        and getattr(sys.stdout, "isatty", None)
        and sys.stdout.isatty()
    )


def clear_line() -> None:
    """Clear the current terminal line cross-platform."""
    if is_atty():
        sys.stdout.write("\r" + " " * 79 + "\r")
        sys.stdout.flush()


def on_progress(current: int, total: int) -> None:
    """Render backup progress in-place on TTYs or decile logs in cron."""
    if total <= 0:
        return
    percent = int((current / total) * 100)
    text = f"[Backup] Progress: {percent}% ({current}/{total} files)"
    if is_atty():
        # Keep visible width at 78 cols to avoid wrap on 80-col terminals
        sys.stdout.write(f"\r{text[:78].ljust(78)}")
        sys.stdout.flush()
    else:
        # Only log every 10% to prevent massive log files in cron jobs
        milestone = (percent // 10) * 10
        if milestone > 0 and milestone not in LOGGED_MILESTONES:
            LOGGED_MILESTONES.add(milestone)
            msg = f"[Backup] Progress: {milestone}% ({current}/{total} files)"
            print(msg)


def on_scanned(msg: str) -> None:
    """Display active scan status in TTY mode without polluting logs."""
    if is_atty():
        # 78 visible columns max: "[Scanning] " is 11 chars -> 67 chars max
        text = f"[Scanning] {msg[:67]}"
        sys.stdout.write(f"\r{text.ljust(78)}")
        sys.stdout.flush()


def on_estimated(size: str) -> None:
    """Print the estimated total backup size."""
    clear_line()
    print(f"Estimated Backup Size: {size}")
    if is_atty():
        print()


def on_no_browsers(
    target: Optional[str] = None, quiet: bool = False
) -> None:
    """Report when no supported browser profiles are found."""
    clear_line()
    out = sys.stderr if quiet else sys.stdout
    if target:
        print(
            f"Error: No profiles found on this system for '{target}'.",
            file=out,
        )
    else:
        print(
            "Error: No supported browser profiles found on this system.",
            file=out,
        )


def on_disk_error(
    required: str, available: str, quiet: bool = False
) -> None:
    """Report insufficient disk space details."""
    clear_line()
    out = sys.stderr if quiet else sys.stdout
    print("Error: Insufficient disk space.", file=out)
    print(f"Required:  {required}", file=out)
    print(f"Available: {available}", file=out)


def print_banner(title: str, quiet: bool = False) -> None:
    """Print a standardized ASCII header banner."""
    if quiet:
        return
    separator = "=" * 40
    print(separator)
    print(title.center(40).rstrip())
    print(separator)


def print_matches(
    matches: Dict[str, List[str]], formatted_size: str, quiet: bool
) -> None:
    """Format and display detected browser profile matches."""
    if not quiet:
        print_banner("DETECTED BROWSER PROFILES")

    total_profiles = 0
    for browser in sorted(matches.keys()):
        paths = matches[browser]
        if not paths:
            continue
        print(f"[{browser}]")
        for path in sorted(paths):
            total_profiles += 1
            print(f"  - {path}")
        print()

    if not quiet:
        print("-" * 40)
        print(f"Total Profiles: {total_profiles}")
        print(f"Estimated Size: {formatted_size}")
        print("=" * 40)


def handle_pipeline_result(
    result: PipelineResult, quiet: bool = False
) -> int:
    """Format and return exit code for pipeline execution outcome."""
    out = sys.stderr if quiet else sys.stdout
    if result == PipelineResult.SUCCESS:
        if not quiet:
            print("=" * 40)
            print("Backup completed successfully.")
            print("=" * 40)
        return 0
    if result == PipelineResult.CANCELLED:
        print("Backup was cancelled.", file=out)
        return 1
    if result in (
        PipelineResult.NO_BROWSERS_FOUND,
        PipelineResult.INSUFFICIENT_DISK_SPACE,
    ):
        return 1
    print(f"Backup failed. Reason: {result.name}", file=out)
    return 1


def print_error(msg: str, quiet: bool = False) -> None:
    """Write a plain-text CLI error message to stdout or stderr."""
    out = sys.stderr if quiet else sys.stdout
    print(msg, file=out)
