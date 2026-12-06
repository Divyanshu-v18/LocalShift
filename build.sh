#!/bin/bash
# Build only; do not launch or alter the existing Swift application.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ "$(uname -s)" != Darwin ]]; then
    echo 'py2app packaging requires macOS.' >&2
    exit 2
fi
python -m pip show py2app >/dev/null || { echo 'Install requirements-packaging.txt first.' >&2; exit 1; }
python localshift_py/setup.py py2app
