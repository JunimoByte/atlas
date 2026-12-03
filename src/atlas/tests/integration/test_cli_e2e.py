"""Atlas | Tests | Integration | Non-UI End-to-End CLI.

Platform-agnostic end-to-end tests exercising the real headless CLI
entrypoint (`python -m atlas.main`) across argument parsing, browser
configuration loading, profile discovery, blacklist filtering, size
estimation, atomic ZIP archiving, CRC-32 verification, and extraction.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import hashlib
import json
import os
import platform
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Dict, List

import pytest

from atlas import cli
from atlas.args import parse_args
from atlas.backup import archive

# =============================================================================
# HELPERS
# =============================================================================

_REPO_ROOT = Path(__file__).resolve().parents[4]


def _firefox_profile_root(fake_home: Path) -> Path:
    """Return an isolated Firefox profile path for the host OS."""
    system = platform.system().lower()
    if system == "windows":
        return fake_home / "AppData" / "Roaming" / "Mozilla" / "Firefox" / (
            "Profiles"
        )
    if system == "darwin":
        return fake_home / "Library" / "Application Support" / "Firefox"
    return fake_home / ".mozilla" / "firefox"


def _isolated_cli_env(fake_home: Path) -> Dict[str, str]:
    """Build subprocess environment pointing home/config paths to tmp_path."""
    env = os.environ.copy()
    home_str = str(fake_home)
    env.update(
        {
            "HOME": home_str,
            "USERPROFILE": home_str,
            "APPDATA": str(fake_home / "AppData" / "Roaming"),
            "LOCALAPPDATA": str(fake_home / "AppData" / "Local"),
            "XDG_CONFIG_HOME": str(fake_home / ".config"),
            "XDG_DATA_HOME": str(fake_home / ".local" / "share"),
            "PYTHONUTF8": "1",
        }
    )
    src_dir = str(_REPO_ROOT / "src")
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        f"{src_dir}{os.pathsep}{existing_pp}" if existing_pp else src_dir
    )
    return env


def _run_atlas_cli(
    args: List[str], env: Dict[str, str]
) -> subprocess.CompletedProcess:
    """Invoke Atlas via its real module entrypoint in headless CLI mode."""
    return subprocess.run(
        [sys.executable, "-m", "atlas.main", *args],
        cwd=str(_REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )


def _sha256(path: Path) -> str:
    """Return SHA-256 hex digest of a file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _seed_firefox_profile(profile_root: Path) -> Dict[str, bytes]:
    """Create synthetic profile files plus blacklisted cache entries."""
    profile_root.mkdir(parents=True, exist_ok=True)
    default_profile = profile_root / "abc123.default-release"
    (default_profile / "extensions").mkdir(parents=True, exist_ok=True)

    included: Dict[str, bytes] = {
        "profiles.ini": b"[Profile0]\nName=default-release\nIsRelative=1\n",
        "abc123.default-release/prefs.js": (
            b'user_pref("browser.startup.homepage", "about:blank");\n'
        ),
        "abc123.default-release/places.sqlite": (
            b"SQLite format 3\x00" + b"\x55" * 256
        ),
        "abc123.default-release/extensions/theme.json": (
            '{"name":"café-theme"}'.encode("utf-8")
        ),
    }
    for rel, content in included.items():
        (profile_root / rel).write_bytes(content)

    # Seed blacklisted folders/files that sizing and archiving must exclude.
    excluded: Dict[str, bytes] = {
        "abc123.default-release/cache2/entries/cached_blob": b"X" * 4096,
        "abc123.default-release/ShaderCache/shader.bin": b"Y" * 2048,
        "abc123.default-release/scratch.tmp": b"Z" * 1024,
        "abc123.default-release/unins000.dat": b"W" * 512,
    }
    for rel, content in excluded.items():
        target = profile_root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)

    return included


def _assert_zip_matches_expected(
    zip_path: Path, restore_dir: Path, expected_files: Dict[str, bytes]
) -> None:
    """Verify ZIP integrity, contents, blacklist exclusions, and SHA-256."""
    assert zip_path.is_file()
    assert not list(zip_path.parent.glob("*.tmp"))

    with zipfile.ZipFile(zip_path, "r") as zf:
        assert zf.testzip() is None
        names = zf.namelist()
        banned_names = (
            "cached_blob",
            "shader.bin",
            "scratch.tmp",
            "unins000.dat",
        )
        for banned in banned_names:
            assert not any(banned in entry for entry in names), (
                f"Blacklisted artifact leaked into archive: {banned}"
            )
        zf.extractall(restore_dir)

    for rel, expected_bytes in expected_files.items():
        matches = list(restore_dir.glob(f"*/{rel}"))
        assert len(matches) == 1, f"Expected restored file at */{rel}"
        expected_digest = hashlib.sha256(expected_bytes).hexdigest()
        assert _sha256(matches[0]) == expected_digest


# =============================================================================
# TESTS — Headless End-to-End CLI Flows
# =============================================================================


def test_cli_e2e_list_backup_verify_and_overwrite(tmp_path: Path) -> None:
    """Verify end-to-end discovery, sizing, backup, CRC check, and update."""
    fake_home = tmp_path / "home"
    output_dir = tmp_path / "backups"
    restore_dir_1 = tmp_path / "restore_1"
    restore_dir_2 = tmp_path / "restore_2"
    profile_root = _firefox_profile_root(fake_home)
    expected_files = _seed_firefox_profile(profile_root)
    env = _isolated_cli_env(fake_home)

    list_proc = _run_atlas_cli(
        ["--list", "--browser", "Firefox", "--json"], env
    )
    assert list_proc.returncode == 0, list_proc.stderr or list_proc.stdout
    list_data = json.loads(list_proc.stdout)
    assert list_data["status"] == "success"
    assert list_data["total_profiles"] == 1
    assert "Firefox" in list_data["browsers"]
    assert (
        Path(list_data["browsers"]["Firefox"][0]).resolve()
        == profile_root.resolve()
    )
    assert list_data["total_bytes"] == sum(
        len(payload) for payload in expected_files.values()
    )

    backup_proc = _run_atlas_cli(
        [
            "--cli",
            "--browser",
            "Firefox",
            "--output",
            str(output_dir),
            "--verify",
            "--json",
        ],
        env,
    )
    assert backup_proc.returncode == 0, (
        backup_proc.stderr or backup_proc.stdout
    )
    backup_data = json.loads(backup_proc.stdout)
    assert backup_data["status"] == "success"
    assert backup_data["total_archives"] == 1
    arc_info = backup_data["archives"][0]
    assert arc_info["name"] == "Firefox.zip"
    assert arc_info["verified"] is True
    assert arc_info["file_count"] == len(expected_files)

    zip_path = output_dir / "Firefox.zip"
    _assert_zip_matches_expected(zip_path, restore_dir_1, expected_files)

    # Update profile and re-run to verify atomic replacement of existing ZIP.
    updated_prefs = b'user_pref("browser.startup.homepage", "about:home");\n'
    (profile_root / "abc123.default-release" / "prefs.js").write_bytes(
        updated_prefs
    )
    expected_files["abc123.default-release/prefs.js"] = updated_prefs

    rerun_proc = _run_atlas_cli(
        [
            "--cli",
            "--browser",
            "Firefox",
            "--output",
            str(output_dir),
            "--verify",
            "--json",
        ],
        env,
    )
    assert rerun_proc.returncode == 0, rerun_proc.stderr or rerun_proc.stdout
    rerun_data = json.loads(rerun_proc.stdout)
    assert rerun_data["status"] == "success"
    assert rerun_data["archives"][0]["verified"] is True
    _assert_zip_matches_expected(zip_path, restore_dir_2, expected_files)


def test_cli_e2e_empty_environment_reports_no_browsers_found(
    tmp_path: Path,
) -> None:
    """Verify clean exit code and JSON status when no profiles exist."""
    fake_home = tmp_path / "empty_home"
    fake_home.mkdir()
    output_dir = tmp_path / "backups"
    env = _isolated_cli_env(fake_home)

    proc = _run_atlas_cli(
        [
            "--cli",
            "--browser",
            "Firefox",
            "--output",
            str(output_dir),
            "--json",
        ],
        env,
    )
    assert proc.returncode == 1
    payload = json.loads(proc.stdout)
    assert payload["status"] == "no_browsers_found"
    assert payload["total_archives"] == 0
    assert not (output_dir / "Firefox.zip").exists()
    assert not list(output_dir.glob("*.tmp"))


def test_cli_e2e_plain_text_mode_prints_summary_and_verify(
    tmp_path: Path,
) -> None:
    """Verify human-readable CLI backup output and verification pass."""
    fake_home = tmp_path / "home"
    output_dir = tmp_path / "backups"
    profile_root = _firefox_profile_root(fake_home)
    _seed_firefox_profile(profile_root)
    env = _isolated_cli_env(fake_home)

    proc = _run_atlas_cli(
        [
            "--cli",
            "--browser",
            "Firefox",
            "--output",
            str(output_dir),
            "--verify",
        ],
        env,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    assert "ATLAS CLI MODE" in proc.stdout
    assert "OK (CRC-32 verified" in proc.stdout
    assert (output_dir / "Firefox.zip").is_file()


@pytest.mark.parametrize(
    "system_name",
    ["Linux", "FreeBSD", "OpenBSD", "DragonFly", "SunOS"],
)
def test_cli_e2e_posix_platforms_end_to_end(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
    system_name: str,
) -> None:
    """Exercise full POSIX CLI flow for Linux, BSDs, and Solaris."""
    fake_home = tmp_path / "home"
    downloads_dir = tmp_path / "xdg_downloads"
    restore_dir = tmp_path / "restore"
    profile_root = fake_home / ".mozilla" / "firefox"
    expected_files = _seed_firefox_profile(profile_root)

    monkeypatch.setattr("platform.system", lambda: system_name)
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("USERPROFILE", str(fake_home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(fake_home / ".config"))
    monkeypatch.setenv("XDG_DOWNLOAD_DIR", str(downloads_dir))
    archive.set_zip_output_dir(None)
    try:
        args = parse_args(
            ["--cli", "--browser", "Firefox", "--verify", "--json"]
        )
        exit_code = cli.run_cli(args)
    finally:
        archive.set_zip_output_dir(None)

    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "success"
    assert payload["total_archives"] == 1
    assert payload["archives"][0]["verified"] is True

    expected_zip = downloads_dir.resolve() / "Backup" / "Firefox.zip"
    assert Path(payload["archives"][0]["archive"]).resolve() == expected_zip
    _assert_zip_matches_expected(expected_zip, restore_dir, expected_files)


def test_cli_e2e_headless_without_display_never_imports_qt(
    tmp_path: Path,
) -> None:
    """Verify headless CLI backup runs without a display server or PyQt."""
    fake_home = tmp_path / "home"
    output_dir = tmp_path / "backups"
    profile_root = _firefox_profile_root(fake_home)
    _seed_firefox_profile(profile_root)

    env = _isolated_cli_env(fake_home)
    env["DISPLAY"] = ""
    env["WAYLAND_DISPLAY"] = ""
    env["QT_QPA_PLATFORM"] = ""

    script = (
        "import json, sys; "
        "sys.argv = ['atlas', '--cli', '--browser', 'Firefox', "
        f"'--output', {str(output_dir)!r}, '--json']; "
        "exit_code = 0\n"
        "try:\n"
        "    from atlas.main import main\n"
        "    main()\n"
        "except SystemExit as exc:\n"
        "    exit_code = int(exc.code or 0)\n"
        "assert 'PyQt5' not in sys.modules and 'PyQt6' not in sys.modules, "
        "'CLI mode unexpectedly imported PyQt'\n"
        "sys.exit(exit_code)"
    )
    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(_REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    payload = json.loads(proc.stdout)
    assert payload["status"] == "success"
    assert (output_dir / "Firefox.zip").is_file()
