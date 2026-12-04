# 14. Linux & POSIX Qt Platform Default: Force XCB Until Next Major Release

Date: 2026-12-02

## Status

Accepted (Intentional Trade-Off — Planned Removal: 2029–2030 Major Release)

## Context

Atlas targets a broad Linux and POSIX compatibility matrix, including older
Ubuntu releases (notably the Ubuntu 20.04 build baseline), AppImage/Flatpak
bundles, BSDs, Solaris, and tiling window managers. On these environments,
allowing Qt (`PyQt5` and `PyQt6`) to auto-select the native `wayland` QPA
plugin on startup causes inconsistent GTK/desktop theming, broken icon/style
integration, and window decoration glitches on older Ubuntu/desktop stacks.

Conversely, Qt's `xcb` backend provides uniform widget styling, predictable
window flags, and consistent native theming across X11 and XWayland sessions,
while `scripts/setup_dev.sh` and the Linux build workflows retain XCB library
compatibility and `appimage.spec` / `main.spec` still bundle Wayland plugins
for explicit opt-in use.

## Decision

Unconditionally default `QT_QPA_PLATFORM` to `"xcb"` on Linux and Unix-like
platforms (`linux`, `freebsd`, `openbsd`, `netbsd`, `dragonfly`, `sunos`) inside
`_configure_linux_environment()` in `src/atlas/compatibility/qt.py` whenever
`QT_QPA_PLATFORM` is unset—including sessions where `WAYLAND_DISPLAY` is set
without `DISPLAY`.

Key boundaries of this rule:

1. **Intentional Overriding Rule:** `_configure_linux_environment()` must
   continue setting `os.environ["QT_QPA_PLATFORM"] = "xcb"` whenever
   `QT_QPA_PLATFORM` is empty or unset, **without** branching out early on
   `WAYLAND_DISPLAY`.
2. **Explicit User/CI Precedence:** Any caller, launcher, test runner, or
   user setting `QT_QPA_PLATFORM` explicitly (for example
   `QT_QPA_PLATFORM=wayland` or `QT_QPA_PLATFORM=offscreen`) takes full
   precedence and is never overwritten.
3. **Regression Protection:** `src/atlas/compatibility/qt.py` documents this
   trade-off inline, and `src/atlas/tests/unit/test_bsd_compatibility.py`
   enforces that Wayland environments still default to `"xcb"` unless
   explicitly overridden.

## Rationale & Rejected Alternative

Auto-detecting pure-Wayland sessions (skipping `"xcb"` whenever
`WAYLAND_DISPLAY` is set and `DISPLAY` is unset) was explicitly evaluated and
rejected for the current major release line:

- **Primary Priority:** Preserving reliable native/GTK theming across older
  Ubuntu installations takes precedence over automatic Wayland fallback until
  those legacy Ubuntu targets age out of support.
- **Controlled Escape Hatch:** Environments without X11/XWayland can still opt
  into native Wayland at launch time via `QT_QPA_PLATFORM=wayland` without
  degrading default theming for everyone else.

## Sunset Plan

- **Revisit Window:** Remove the unconditional `"xcb"` assignment in the next
  major release cycle (**2029 or 2030 build**), once older Ubuntu releases are
  no longer within the project's compatibility baseline and Qt6 Wayland
  theming is uniform across all supported distributions.
- Until that major release, future audits and cleanups should treat this
  check as **essential, intentional compatibility policy**—not dead or
  over-engineered code.

## Consequences

- **Positive:** Consistent GTK/system theming, window decorations, and dialog
  behavior across older Ubuntu releases, X11, XWayland, and tiling WMs.
- **Negative / Accepted Trade-Off:** Pure-Wayland systems without XWayland
  (or Flatpak sessions lacking `--socket=fallback-x11`) require setting
  `QT_QPA_PLATFORM=wayland` explicitly until the 2029/2030 removal milestone.
- **Maintenance:** Automated unit tests in
  [`test_bsd_compatibility.py`](../../src/atlas/tests/unit/test_bsd_compatibility.py)
  prevent accidental removal before the target major release.
