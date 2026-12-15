# 10. FreeBSD Package Distribution

Date: 2026-12-15

## Status

Accepted (Updated for FreeBSD 14+ `.pkg`-Only Distribution)

## Context

Following the implementation of Linux Flatpak packaging, we needed a clean,
maintainable way to distribute Atlas on FreeBSD and GhostBSD. While
PyInstaller compiles natively on FreeBSD, shipping raw `.tar` archives with a
custom `install_bsd.sh` script left untracked files in `/usr/local/` with no
clean uninstall path and duplicated `.desktop` metadata and legacy FreeBSD 13
(`compat13x-amd64`) compatibility checks.

FreeBSD has a native package manager (`pkg`) that handles installation, XDG
desktop entries, and clean removal (`pkg delete atlas`) via `.pkg` archives.
While `.pkg` enforces major-branch ABI checks (`FreeBSD:14:amd64`,
`FreeBSD:15:amd64`), building via a CI version matrix keeps major-branch
coverage simple (at most 1–2 active FreeBSD major releases at any time).

## Decision

We standardize on native FreeBSD `.pkg` archives as the sole prebuilt
FreeBSD release format, built by [`scripts/build_pkg.sh`](../../scripts/build_pkg.sh)
and triggered by [`.github/workflows/build_bsd.yml`](../../.github/workflows/build_bsd.yml):

1. **Single Native Format (`.pkg`):** CI runs `bash scripts/build_pkg.sh` to
   freeze the single-file PyInstaller binary (`main.spec`) and package it with
   `/usr/local/bin/atlas`, SVG icon, `atlas.desktop`, and `LICENSE`.
2. **Retire `.tar` + `install_bsd.sh`:** Removed the standalone `.tar` archive,
   `scripts/install_bsd.sh`, and legacy FreeBSD 13 `compat13x-amd64` ABI shims.
3. **Major-Version CI Matrix:** Keep `matrix.release` in `build_bsd.yml`
   using leading major versions (`['14', '15']`) so `vmactions/freebsd-vm`
   tracks the latest supported `14.x` and `15.x` VM images automatically.

## Consequences

- **Positive:** FreeBSD and GhostBSD users get native package management
  (`sudo pkg add Atlas-FreeBSD14-x64.pkg` or `Atlas-FreeBSD15-x64.pkg`, and
  `sudo pkg delete atlas`) with proper XDG desktop integration.
- **Positive:** Eliminates `install_bsd.sh`, duplicate `.desktop` templates,
  and FreeBSD 13 compatibility code.
- **Negative:** Each `.pkg` targets one major FreeBSD ABI (`FreeBSD:14:amd64`
  or `FreeBSD:15:amd64`). Source installs via `pip` + system `py*-qt6-pyqt`
  remain available for other BSD variants (`OpenBSD`, `NetBSD`,
  `DragonFly BSD`).
