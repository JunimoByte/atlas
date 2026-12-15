"""Atlas | Tests | Packaging Metadata.

Guard PEP 508 markers against host kernel versions that are not PEP 440.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import ast
import importlib.util
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Dict, List

import pytest
from packaging.markers import default_environment
from packaging.requirements import Requirement

# =============================================================================
# CONSTANTS
# =============================================================================

PYPROJECT_PATH = Path(__file__).resolve().parents[4] / "pyproject.toml"


# =============================================================================
# HELPERS
# =============================================================================


def _runtime_requirements() -> List[Requirement]:
    """Read the simple runtime dependency list without a TOML dependency."""
    requirements: List[Requirement] = []
    in_dependencies = False

    for line in PYPROJECT_PATH.read_text(encoding="utf-8").splitlines():
        if line.strip() == "dependencies = [":
            in_dependencies = True
            continue
        if in_dependencies and line.strip() == "]":
            break
        if not in_dependencies:
            continue

        match = re.match(r'^\s*"(?P<requirement>[^"]+)",\s*$', line)
        if match:
            requirements.append(Requirement(match.group("requirement")))

    return requirements


def _environment(
    platform_system: str, python_version: str
) -> Dict[str, str]:
    """Build a marker environment with a common non-PEP-440 kernel string."""
    environment = default_environment()
    environment.update(
        {
            "platform_system": platform_system,
            "platform_release": "6.17.0-1022-azure",
            "python_version": python_version,
            "python_full_version": f"{python_version}.0",
            "sys_platform": platform_system.lower(),
        }
    )
    return environment


# =============================================================================
# TESTS
# =============================================================================


def test_runtime_markers_handle_non_pep440_kernel_releases() -> None:
    """Dependency selection cannot parse Linux kernel strings as versions."""
    requirements = _runtime_requirements()

    linux_py38 = {
        requirement.name
        for requirement in requirements
        if requirement.marker
        and requirement.marker.evaluate(_environment("Linux", "3.8"))
    }
    linux_py39 = {
        requirement.name
        for requirement in requirements
        if requirement.marker
        and requirement.marker.evaluate(_environment("Linux", "3.9"))
    }

    assert linux_py38 == {"PyQt5"}
    assert linux_py39 == {"PyQt6"}


def _load_pyinstaller_common():
    """Import scripts/pyinstaller_common.py without modifying sys.path."""
    repo_root = PYPROJECT_PATH.parent
    module_path = repo_root / "scripts" / "pyinstaller_common.py"
    spec = importlib.util.spec_from_file_location(
        "pyinstaller_common", module_path
    )
    module = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_pyinstaller_specs_parse_and_build_config() -> None:
    """Verify both specs parse cleanly and build_analysis_config succeeds."""
    repo_root = PYPROJECT_PATH.parent
    for spec_name in ("appimage.spec", "main.spec"):
        source = (repo_root / spec_name).read_text(encoding="utf-8")
        ast.parse(source, filename=spec_name)

    common = _load_pyinstaller_common()
    config = common.build_analysis_config(
        "test.spec",
        lambda pkg, subdir="": [(f"{pkg}/{subdir}", subdir)],
        linux_only_libpython=True,
    )
    assert "src" in config["pathex"]
    assert ("configs/*", "configs") in config["datas"]
    assert "socket" in config["excludes"]
    assert config["hiddenimports"]


def test_prune_unused_qt_binaries_strips_qt5_qwebgl_chain() -> None:
    """Prune Qt5 WebGL/network binaries pulled in by hook-PyQt5.QtGui."""
    common = _load_pyinstaller_common()
    analysis = SimpleNamespace(
        binaries=[
            ("PyQt5\\Qt5\\bin\\Qt5Core.dll", "Qt5Core.dll", "BINARY"),
            ("PyQt5\\Qt5\\bin\\Qt5Widgets.dll", "Qt5Widgets.dll", "BINARY"),
            ("PyQt5\\Qt5\\bin\\Qt5Network.dll", "Qt5Network.dll", "BINARY"),
            (
                "PyQt5\\Qt5\\bin\\Qt5WebSockets.dll",
                "Qt5WebSockets.dll",
                "BINARY",
            ),
            (
                "PyQt5\\Qt5\\plugins\\platforms\\qwebgl.dll",
                "qwebgl.dll",
                "BINARY",
            ),
            (
                "PyQt5\\Qt5\\plugins\\platforms\\qwindows.dll",
                "qwindows.dll",
                "BINARY",
            ),
        ]
    )
    common.prune_unused_qt_binaries(analysis, "PyQt5")
    remaining = [name for name, _, _ in analysis.binaries]
    assert remaining == [
        "PyQt5\\Qt5\\bin\\Qt5Core.dll",
        "PyQt5\\Qt5\\bin\\Qt5Widgets.dll",
        "PyQt5\\Qt5\\plugins\\platforms\\qwindows.dll",
    ]


def test_enforce_offline_payload_blocks_network_modules() -> None:
    """Offline packaging gate must reject network modules and binaries."""
    common = _load_pyinstaller_common()
    clean = SimpleNamespace(
        pure=[("atlas.main", "src/atlas/main.py", "PYMODULE")],
        binaries=[("Qt6Core.dll", "Qt6Core.dll", "BINARY")],
    )
    common.enforce_offline_payload(clean)

    blocked_mod = SimpleNamespace(
        pure=[("socket", "socket.py", "PYMODULE")],
        binaries=[],
    )
    with pytest.raises(SystemExit, match="Offline packaging policy blocked"):
        common.enforce_offline_payload(blocked_mod)

    blocked_bin = SimpleNamespace(
        pure=[],
        binaries=[("Qt6WebEngineCore.dll", "Qt6WebEngineCore.dll", "BINARY")],
    )
    with pytest.raises(SystemExit, match="Offline packaging policy blocked"):
        common.enforce_offline_payload(blocked_bin)

    blocked_ws = SimpleNamespace(
        pure=[],
        binaries=[
            ("libQt6WebSockets.so.6", "libQt6WebSockets.so.6", "BINARY")
        ],
    )
    with pytest.raises(SystemExit, match="Offline packaging policy blocked"):
        common.enforce_offline_payload(blocked_ws)


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
