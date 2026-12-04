"""Atlas | Packages.

Utility packages for browser detection, configuration
loading, and theming.

Note: ``integration`` and ``permissions`` are purposely not
re-exported here.  Both modules import from ``atlas.display``,
so including them would create a circular import with
``atlas.display.popup``, which imports ``atlas.lib.themes``
and therefore triggers this ``__init__``. Theme helpers are loaded
lazily so CLI execution does not import PyQt.
"""

from typing import Any

from .browsers import grab, verify_entries
from .read import load_json

__all__ = [
    "verify_entries",
    "grab",
    "load_json",
    "initialize",
    "apply",
    "backdrop",
    "icon",
]

_THEME_EXPORTS = {"initialize", "apply", "backdrop", "icon"}


# Do NOT convert to top-level imports: headless --cli runs without PyQt.
def __getattr__(name: str) -> Any:
    """Lazily import Qt-dependent theme helpers on first access."""
    if name in _THEME_EXPORTS:
        from . import themes

        return getattr(themes, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
