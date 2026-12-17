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

    linux_py312 = {
        requirement.name
        for requirement in requirements
        if requirement.marker
        and requirement.marker.evaluate(_environment("Linux", "3.12"))
    }
    linux_py313 = {
        requirement.name
        for requirement in requirements
        if requirement.marker
        and requirement.marker.evaluate(_environment("Linux", "3.13"))
    }

    assert linux_py312 == {"PyQt6"}
    assert linux_py313 == {"PyQt6"}


def test_bsd_has_no_pypi_qt_runtime_requirement() -> None:
    """BSD uses native Qt packages instead of PyPI wheels."""
    requirements = _runtime_requirements()

    for platform_system in ("FreeBSD", "OpenBSD"):
        active = {
            requirement.name
            for requirement in requirements
            if requirement.marker
            and requirement.marker.evaluate(
                _environment(platform_system, "3.12")
            )
        }
        assert active == set()


def _load_script_module(name: str, filename: str):
    """Import a module from scripts/ without modifying sys.path."""
    module_path = PYPROJECT_PATH.parent / "scripts" / filename
    spec = importlib.util.spec_from_file_location(name, module_path)
    module = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_pyinstaller_specs_parse_and_build_config() -> None:
    """Verify main.spec parses cleanly and build_analysis_config succeeds."""
    repo_root = PYPROJECT_PATH.parent
    source = (repo_root / "main.spec").read_text(encoding="utf-8")
    ast.parse(source, filename="main.spec")

    common = _load_script_module("pyinstaller_common", "pyinstaller_common.py")
    config = common.build_analysis_config("test.spec")
    assert "src" in config["pathex"]
    assert ("configs/*", "configs") in config["datas"]
    assert ("assets/icons/*", "assets/icons") in config["datas"]
    assert "socket" in config["excludes"]
    assert config["hiddenimports"]


def test_verify_release_bump_version_updates_all_manifests(
    tmp_path: Path,
) -> None:
    """Verify --bump updates pyproject.toml, MSIX, and Flatpak metainfo."""
    vr = _load_script_module("verify_release", "verify_release.py")

    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "atlas"\nversion = "1.3"\n', encoding="utf-8"
    )
    msix = tmp_path / "installer" / "msix" / "AppxManifest.xml"
    msix.parent.mkdir(parents=True)
    msix.write_text(
        '<Package>\n  <Identity Name="Atlas" Version="1.3.0.0" />\n</Package>',
        encoding="utf-8",
    )
    meta = (
        tmp_path
        / "installer"
        / "flatpak"
        / "io.github.junimobyte.Atlas.metainfo.xml"
    )
    meta.parent.mkdir(parents=True)
    meta.write_text(
        '<component>\n  <releases>\n    <release version="1.3" '
        'date="2026-12-14" />\n  </releases>\n</component>\n',
        encoding="utf-8",
    )

    updated = vr.bump_version(
        "1.4.2", release_date="2027-01-15", root=tmp_path
    )
    assert len(updated) == 3
    assert 'version = "1.4.2"' in (tmp_path / "pyproject.toml").read_text(
        encoding="utf-8"
    )
    assert 'Version="1.4.2.0"' in msix.read_text(encoding="utf-8")
    assert '<release version="1.4.2" date="2027-01-15" />' in meta.read_text(
        encoding="utf-8"
    )


def test_enforce_offline_payload_blocks_network_modules() -> None:
    """Offline packaging gate must reject network modules and binaries."""
    common = _load_script_module("pyinstaller_common", "pyinstaller_common.py")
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
