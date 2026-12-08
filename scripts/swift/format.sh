#!/usr/bin/env bash
# scripts/format.sh - Format Swift code
# Usage: ./scripts/format.sh [--fix] [--check] [--verbose] [--help]

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$(dirname "$SCRIPT_DIR")")"

CHECK=false
VERBOSE=false

while [[ $# -gt 0 ]]; do
    case $1 in
        --fix)
            shift
            ;;
        --check)
            CHECK=true
            shift
            ;;
        --verbose)
            VERBOSE=true
            shift
            ;;
        --help)
            cat << EOF
Usage: $(basename "$0") [OPTIONS]

Format Swift code using swift-format (install: brew install swift-format).

OPTIONS:
    --fix       Apply formatting (default, writes in place)
    --check     Check only, fail if formatting needed
    --verbose   Show detailed output
    --help      Display this help message

EXIT CODES:
    0           Code is properly formatted
    1           Formatting issues found
EOF
            exit 0
            ;;
        *)
            echo "Error: Unknown option: $1" >&2
            exit 2
            ;;
    esac
done

cd "$PROJECT_ROOT"

if $VERBOSE; then
    set -x
fi

echo "=== Formatting (swift-format) ==="

if $CHECK; then
    swift-format lint --strict --recursive Sources swift-tests || \
        { echo "✗ Format check failed" >&2; exit 1; }
    echo "✓ Code formatting check passed"
else
    swift-format format --in-place --recursive Sources swift-tests || \
        { echo "✗ Formatting failed" >&2; exit 1; }
    echo "✓ Code formatted successfully"
fi
exit 0
