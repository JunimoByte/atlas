"""Atlas | Backup.

Browser profile backup and compression management.
"""

from typing import Any

from .archive import (
    ZIP_OUTPUT_DIR,
    compress,
    get_zip_output_dir,
    set_zip_output_dir,
)
from .pipeline import Pipeline
from .profile import find_profile, get_browser_name_from_path
from .size import (
    check_disk_space,
    create_output_dir,
    format_size,
    get_directory_size,
)

__all__ = [
    "Worker",
    "Pipeline",
    "find_profile",
    "get_browser_name_from_path",
    "format_size",
    "get_directory_size",
    "create_output_dir",
    "check_disk_space",
    "compress",
    "ZIP_OUTPUT_DIR",
    "get_zip_output_dir",
    "set_zip_output_dir",
]


# Do NOT convert to a top-level import: headless --cli runs without PyQt.
def __getattr__(name: str) -> Any:
    """Lazily expose Worker so headless CLI imports never pull in Qt."""
    if name == "Worker":
        from .worker import Worker

        return Worker
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
