# 14. Linux & POSIX Qt Platform Default: Selective XCB with Modern Wayland Support

Date: 2026-12-04

## Status

Accepted (Revised 2026-12-04 — Sunset Planned: 2029–2030 Major Release)

## Context

Atlas targets a broad Linux and POSIX compatibility matrix, including older
Ubuntu releases (notably the Ubuntu 20.04/22.04 baselines), AppImage/Flatpak
bundles, BSDs, Solaris, and tiling window managers. Allowing Qt (`PyQt5` and
`PyQt6`) to auto-select the native `wayland` QPA plugin unconditionally on older
distributions causes inconsistent GTK/desktop theming and window decoration
glitches, while tiling window managers benefit from consistent X11/XWayland
window handling.

However, forcing `QT_QPA_PLATFORM="xcb"` unconditionally breaks environments
where `DISPLAY` is absent while `WAYLAND_DISPLAY` is set—most notably Flatpak's
`--socket=fallback-x11` on Wayland hosts (which omits `DISPLAY`, causing a fatal
`qt.qpa.xcb: could not connect to display` startup failure) and pure-Wayland
compositors without XWayland. Additionally, inside Flatpak KDE Plasma sessions,
`QT_QPA_PLATFORMTHEME` is unset and sandboxed `$XDG_CONFIG_HOME` hides
`kdeglobals`, preventing Breeze/Plasma theme inheritance.

## Decision

Select `"xcb"` selectively in `_configure_linux_environment()` inside
`src/atlas/compatibility/qt.py` (using shared POSIX/distro detection helpers in
`src/atlas/lib/system.py`) instead of unconditionally forcing it:

1. **Preserve User/CI Overrides:** If `QT_QPA_PLATFORM` is already set, leave
   it untouched.
2. **Flatpak KDE Theme Inheritance:** Inside Flatpak (`FLATPAK_ID`) on KDE
   Plasma sessions, default `QT_QPA_PLATFORMTHEME` to `"kde"` unless already set,
   paired with `--filesystem=xdg-config/kdeglobals:ro` in
   `installer/flatpak/io.github.junimobyte.Atlas.yml`.
3. **Allow Native Wayland Where Safe:** Leave `QT_QPA_PLATFORM` unset (so Qt
   selects native `wayland`) when:
   - `WAYLAND_DISPLAY` is set without `DISPLAY` (pure Wayland or Flatpak
     `fallback-x11` on Wayland),
   - running inside Flatpak (`org.kde.Platform` 6.8 runtime), or
   - running on a non-frozen, modern non-tiling Linux desktop outside
     Flatpak (such as Arch/CachyOS, Ubuntu 24.04+, Debian 13+, Fedora 40+,
     Linux Mint 22+, or openSUSE Tumbleweed).
4. **Retain `xcb` for Compatibility Baselines:** Default `QT_QPA_PLATFORM` to
   `"xcb"` (and `GDK_BACKEND` to `"x11"` in frozen non-Flatpak Linux builds when
   `DISPLAY` is set, preventing Ubuntu 20.04 GTK3 `gdkscreen-wayland` schema
   aborts on GNOME 40+) on X11-only and headless sessions (neither display set),
   PyInstaller-frozen Linux binaries with `DISPLAY`, non-Linux POSIX systems
   (BSD/Solaris with XWayland), tiling window managers (when `DISPLAY` is
   present), and older Linux releases (`ubuntu < 24`, `pop < 24`,
   `linuxmint < 22`, `debian < 13`, `fedora < 40`, `rhel`/`centos`/`rocky`/
   `almalinux < 10`, `opensuse-leap < 16`, or `bionic`/`focal`/`jammy`
   `UBUNTU_CODENAME` derivatives).

## Sunset Plan

- **Revisit Window:** Remove the legacy-distro `"xcb"` fallback in the
  **2029 or 2030 major release**, once older Ubuntu/Debian/RHEL releases age
  out of Atlas's support matrix and Qt Wayland behavior is uniform everywhere.

## Consequences

- **Positive:** Preserves X11/XWayland theming and tiling WM consistency on
  older distributions and BSDs, while fixing Flatpak startup and enabling native
  Wayland + KDE Breeze inheritance on modern Wayland systems.
- **Negative / Accepted Trade-Off:** Version-based legacy detection assumes
  distros follow standard `/etc/os-release` keys (`ID`, `VERSION_ID`, or
  `UBUNTU_CODENAME`); uncommon legacy derivatives still have the
  `QT_QPA_PLATFORM=xcb` override.
- **Maintenance:** Automated unit tests in
  [`test_bsd_compatibility.py`](../../src/atlas/tests/unit/test_bsd_compatibility.py)
  cover BSD, X11, pure-Wayland, Flatpak KDE, tiling WM, legacy Ubuntu, and
  modern Wayland behavior.
