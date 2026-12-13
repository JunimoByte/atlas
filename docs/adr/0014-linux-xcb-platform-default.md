# 14. Linux & POSIX Qt Platform Policy: Wayland Preferred with Safe XCB Fallback

Date: 2026-12-13

## Status

Accepted (Modernized for Ubuntu 24.04 LTS+ / PyQt6 6.8+ Baseline)

## Context

Earlier Atlas builds packaged against Ubuntu 20.04 LTS (`glibc 2.31`, GTK
`3.24.20`, `PyQt6 < 6.8`) and supported legacy distributions (`<= 22.04`) plus
`PyQt5`. On that baseline, running native Wayland in frozen PyInstaller builds
triggered GTK3 GSettings schema aborts on modern GNOME desktops and inconsistent
theming on older Ubuntu stacks.

Now that `next` targets Ubuntu 24.04 LTS+ (`glibc 2.39`, GTK `3.24.41+`,
`GLib 2.80+`, `PyQt6 >= 6.8`) and modern Flatpak runtimes (`org.kde.Platform`
`6.8`), native Qt Wayland is stable and preferred on standard Wayland desktops.

## Decision

Prefer native Wayland in `_configure_linux_environment()` inside
`src/atlas/compatibility/qt.py`, reserving `"xcb"` strictly for cases where
Wayland is unavailable or XWayland is explicitly safer:

1. **Preserve User/CI Overrides:** If `QT_QPA_PLATFORM` is already set, leave
   it untouched.
2. **Flatpak KDE Theme Inheritance:** Inside Flatpak (`FLATPAK_ID`) on KDE
   Plasma sessions, default `QT_QPA_PLATFORMTHEME` to `"kde"` unless already set,
   paired with `--filesystem=xdg-config/kdeglobals:ro` in
   `installer/flatpak/io.github.junimobyte.Atlas.yml`.
3. **Prefer Native Wayland:** Leave `QT_QPA_PLATFORM` unset (letting Qt select
   `wayland`) whenever `WAYLAND_DISPLAY` is set:
   - on non-tiling Linux desktops (both native/Flatpak and Ubuntu 24.04+
     AppImage builds),
   - inside Flatpak sandboxes (`org.kde.Platform`), or
   - in pure-Wayland sessions where `DISPLAY` is unset (even on tiling WMs).
4. **Safe XCB Fallback:** Default `QT_QPA_PLATFORM` to `"xcb"` only for
   X11-only and headless sessions (`WAYLAND_DISPLAY` unset), non-Linux POSIX
   systems (BSD/Solaris with `DISPLAY`), and tiling window managers when
   `DISPLAY` is present.

## Consequences

- **Positive:** Native Wayland HiDPI/fractional scaling works by default across
  modern Linux desktops and AppImage/Flatpak builds, without maintaining legacy
  `os-release` heuristics or `GDK_BACKEND=x11` workarounds.
- **Maintenance:** Covered by automated unit tests in
  [`test_bsd_compatibility.py`](../../src/atlas/tests/unit/test_bsd_compatibility.py).
