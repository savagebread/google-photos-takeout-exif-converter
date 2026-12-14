#!/bin/bash
# run.sh — Wrapper script for exif-updater.py
#
# Usage:
#   ./run.sh [DIRECTORY] [--dry-run] [--report FILE]
#
# If no directory is specified, uses the current directory.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCRIPT="$SCRIPT_DIR/exif-updater.py"

# Check for exiv2
if ! command -v exiv2 &>/dev/null; then
    echo "Error: exiv2 not found."
    echo "Install it with:"
    echo "  Debian/Ubuntu: sudo apt install exiv2"
    echo "  Fedora:        sudo dnf install exiv2"
    echo "  macOS:         brew install exiv2"
    echo "  Arch:          sudo pacman -S exiv2"
    exit 1
fi

# Check for Python 3
if ! command -v python3 &>/dev/null; then
    echo "Error: python3 not found."
    exit 1
fi

# Check Python version
PYTHON_VERSION=$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
PYTHON_MAJOR=$(echo "$PYTHON_VERSION" | cut -d. -f1)
PYTHON_MINOR=$(echo "$PYTHON_VERSION" | cut -d. -f2)

if [ "$PYTHON_MAJOR" -lt 3 ] || ([ "$PYTHON_MAJOR" -eq 3 ] && [ "$PYTHON_MINOR" -lt 8 ]); then
    echo "Error: Python 3.8+ required (found $PYTHON_VERSION)."
    exit 1
fi

# Pass all arguments to the Python script
exec python3 "$SCRIPT" "$@"
