#!/bin/bash

# Build only; do not launch the application.

set -euo pipefail

cd "$(dirname "$0")/.."

if [[ "$(uname -s)" != Darwin ]]; then
    echo "py2app packaging requires macOS." >&2
    exit 2
fi

if [[ -z "${VIRTUAL_ENV:-}" ]]; then
    echo "Activate the LocalShift virtual environment first." >&2
    exit 1
fi

python -m pip show py2app >/dev/null || {
    echo "Install requirements-packaging.txt first." >&2
    exit 1
}

python -m localshift_py.setup py2app
