#!/usr/bin/env bash
# =============================================================================
# Atlas dev environment setup — Linux / macOS / BSD
#
#  Usage:  source scripts/setup_dev.sh   (from the project root)
# =============================================================================

if [ -z "${BASH_VERSION:-}" ]; then
    echo "ERROR: Run this script in bash: source scripts/setup_dev.sh" >&2
    return 1 2>/dev/null || exit 1
fi

if [ "${BASH_SOURCE[0]}" = "${0}" ]; then
    echo "ERROR: This script must be sourced, not executed directly."
    echo "       Run: source scripts/setup_dev.sh"
    exit 1
fi

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_PATH="$PROJECT_ROOT/venv"

is_bsd() {
    [[ "$OSTYPE" == freebsd* || "$OSTYPE" == openbsd* || \
       "$OSTYPE" == netbsd*  || "$OSTYPE" == dragonfly* ]]
}

check_linux_xcb() {
    [[ "$OSTYPE" == linux* ]] || return 0
    command -v ldconfig >/dev/null 2>&1 || return 0

    local lib missing=()
    for lib in libxcb-cursor.so.0 libxcb-icccm.so.4 libxcb-image.so.0 \
               libxcb-keysyms.so.1 libxcb-render-util.so.0 libxcb-xkb.so.1 \
               libxkbcommon-x11.so.0; do
        ldconfig -p 2>/dev/null | grep -Fq "$lib" || missing+=("$lib")
    done

    if [ "${#missing[@]}" -gt 0 ]; then
        echo "Note: Missing optional X11 XCB libs (Wayland works without them):"
        printf '  - %s\n' "${missing[@]}"
        echo "      Install your distro's xcb/xkbcommon-x11 packages for X11 runs."
    fi
}

_bsd_pyqt_python() {
    local pyqt_pkg ver_flat
    pyqt_pkg=$(pkg search -q "qt6-pyqt" 2>/dev/null \
        | grep -E "^py[0-9]+-qt6-pyqt" | sort -V | tail -n 1) || true
    if [ -z "$pyqt_pkg" ]; then
        echo "python3"
        return
    fi
    ver_flat=$(echo "$pyqt_pkg" | grep -oE "^py[0-9]+" | tr -d 'py') || true
    echo "python${ver_flat:0:1}.${ver_flat:1}"
}

setup_venv() {
    if [ -f "$VENV_PATH/bin/activate" ]; then
        echo "Existing virtual environment found."
        return 0
    fi

    echo "Creating virtual environment..."
    if is_bsd; then
        local py_bin
        py_bin=$(_bsd_pyqt_python)
        if ! command -v "$py_bin" >/dev/null 2>&1; then
            echo "ERROR: $py_bin not found. Install Python via pkg." >&2
            return 1
        fi
        "$py_bin" -m venv --system-site-packages "$VENV_PATH"
        return
    fi

    if ! command -v python3 >/dev/null 2>&1; then
        echo "ERROR: python3 not found. Install Python 3.12+ and retry." >&2
        return 1
    fi
    if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)'; then
        echo "ERROR: Python 3.12+ is required (found $(python3 -V 2>&1))." >&2
        return 1
    fi
    python3 -m venv "$VENV_PATH" || {
        echo "ERROR: Failed to create venv. Install python3-venv and retry." >&2
        return 1
    }
}

_verify_bsd_qt() {
    python -c "import PyQt6.QtCore" 2>/dev/null && return 0
    local qt_pkg py_dot
    qt_pkg=$(pkg search -q "qt6-pyqt" 2>/dev/null \
        | grep -E "^py[0-9]+-qt6-pyqt" | sort -V | tail -n 1) || true
    py_dot=$(python -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
    echo "ERROR: PyQt6 not visible in venv (Python $py_dot)." >&2
    echo "       Install via pkg (e.g. sudo pkg install ${qt_pkg:-py312-qt6-pyqt}) and re-run." >&2
    return 1
}

_main() {
    check_linux_xcb
    setup_venv || return 1

    echo "Activating virtual environment..."
    # shellcheck disable=SC1091
    source "$VENV_PATH/bin/activate" || return 1

    if ! python -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)'; then
        echo "ERROR: Existing venv uses $(python -V 2>&1); Python 3.12+ required." >&2
        return 1
    fi

    echo "Upgrading pip..."
    python -m pip install --upgrade pip --quiet || true

    echo "Installing dev and packaging dependencies..."
    if is_bsd; then
        python -m pip install --quiet -e "${PROJECT_ROOT}[dev]" || return 1
        _verify_bsd_qt || return 1
        python -m pip install --quiet "pyinstaller>=6.0" || \
            echo "WARNING: PyInstaller installation failed (optional on BSD)."
    else
        python -m pip install --quiet -e "${PROJECT_ROOT}[dev,gui]" || return 1
    fi

    echo ""
    echo "Dev environment ready! Venv: $VENV_PATH"
}

_main
