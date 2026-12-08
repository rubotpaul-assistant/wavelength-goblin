#!/usr/bin/env bash
# Run the SwiftLint hook only on its supported macOS toolchain.

set -euo pipefail

if [[ "$(uname -s)" != "Darwin" ]]; then
    echo "SwiftLint: deferred to the required macOS CI gate"
    exit 0
fi

if ! command -v swiftlint &> /dev/null; then
    echo "Error: swiftlint is required on macOS" >&2
    exit 2
fi

swiftlint lint --strict
