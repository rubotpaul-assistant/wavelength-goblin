#!/usr/bin/env bash
# Run the Swift format hook only on its supported macOS toolchain.

set -euo pipefail

if [[ "$(uname -s)" != "Darwin" ]]; then
    echo "swift-format: deferred to the required macOS CI gate"
    exit 0
fi

if ! command -v swift-format &> /dev/null; then
    echo "Error: swift-format is required on macOS" >&2
    exit 2
fi

swift-format lint --strict "$@"
