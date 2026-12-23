#!/bin/sh
# Installs MusicalTerm for the current user, in a folder of its own. Nothing here needs sudo.
#   install:  curl -fsSL https://anasarfeen123.github.io/MusicalTerm/install.sh | sh
#   remove:   curl -fsSL https://anasarfeen123.github.io/MusicalTerm/install.sh | sh -s -- --uninstall
set -eu

SOURCE="${MUSICALTERM_SOURCE:-https://github.com/Anasarfeen123/MusicalTerm/archive/refs/heads/main.zip}"
HOME_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/musicalterm"
BIN_DIR="$HOME/.local/bin"
STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/musicalterm"

say() { printf '%s\n' "$*"; }
die() { printf '\n✕ %s\n' "$*" >&2; exit 1; }

main() {
    case "${1:-}" in
        --uninstall)
            if [ -f "$HOME_DIR/.musicalterm" ]; then rm -rf "$HOME_DIR"; fi
            if [ -L "$BIN_DIR/musicalterm" ]; then rm -f "$BIN_DIR/musicalterm"; fi
            say "MusicalTerm is removed. Your favourites and settings are still in $STATE_DIR"
            exit 0 ;;
        "") ;;
        *) die "Unknown option: $1 (use no option to install, or --uninstall)" ;;
    esac

    [ "$(id -u)" -ne 0 ] || [ -n "${MUSICALTERM_ALLOW_ROOT:-}" ] || die "Run this as yourself, without sudo."
    case "$(uname -s)" in
        Linux|Darwin) ;;
        *) die "MusicalTerm runs on Linux and macOS. On Windows, install WSL and run this inside it." ;;
    esac

    say "♫ Installing MusicalTerm"

    PYTHON=""
    for p in python3 python3.14 python3.13 python3.12 python3.11 python3.10; do
        if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
            PYTHON=$p
            break
        fi
    done
    [ -n "$PYTHON" ] || die "Python 3.10 or newer is needed. Get it from your package manager or https://python.org"

    if [ -e "$HOME_DIR" ] && [ ! -f "$HOME_DIR/.musicalterm" ] && [ -n "$(ls -A "$HOME_DIR" 2>/dev/null)" ]; then
        die "$HOME_DIR already exists and wasn't made by this installer. Move it away first."
    fi
    if [ -e "$BIN_DIR/musicalterm" ] && [ ! -L "$BIN_DIR/musicalterm" ]; then
        die "$BIN_DIR/musicalterm already exists. Move it away first."
    fi
    mkdir -p "$HOME_DIR" "$BIN_DIR"
    : > "$HOME_DIR/.musicalterm"

    say "  making a private Python environment"
    if ! "$PYTHON" -m venv --clear "$HOME_DIR/venv" >"$HOME_DIR/install.log" 2>&1; then
        die "Python couldn't make an environment. On Debian or Ubuntu run: sudo apt install python3-venv
  Details: $HOME_DIR/install.log"
    fi
    say "  downloading MusicalTerm and yt-dlp"
    "$HOME_DIR/venv/bin/python" -m pip install --disable-pip-version-check "$SOURCE" >>"$HOME_DIR/install.log" 2>&1 ||
        die "The download or install failed. Details: $HOME_DIR/install.log"
    ln -sf "$HOME_DIR/venv/bin/musicalterm" "$BIN_DIR/musicalterm"

    say ""
    "$BIN_DIR/musicalterm" --check || true
    say ""
    case ":$PATH:" in
        *":$BIN_DIR:"*) say "Done. Start it with:  musicalterm" ;;
        *) say "Done. Add this line to your shell's settings, then open a new terminal:"
           say "  export PATH=\"\$HOME/.local/bin:\$PATH\"" ;;
    esac
}

main "$@"
