#!/usr/bin/env bash
# scripts/lint.sh - Run linting with SwiftLint
# Usage: ./scripts/lint.sh [--fix] [--verbose] [--help]

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$(dirname "$SCRIPT_DIR")")"

FIX=false
VERBOSE=false

while [[ $# -gt 0 ]]; do
    case $1 in
        --fix)
            FIX=true
            shift
            ;;
        --verbose)
            VERBOSE=true
            shift
            ;;
        --help)
            cat << EOF
Usage: $(basename "$0") [OPTIONS]

Run linting using SwiftLint (install: brew install swiftlint).

Reads .swiftlint.yml at the project root, which enforces
cyclomatic_complexity <= 10 and the crash-safety/security opt-in rules.

OPTIONS:
    --fix       Auto-fix linting issues where possible
    --verbose   Show detailed output
    --help      Display this help message

EXIT CODES:
    0           All checks passed
    1           Linting issues found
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

echo "=== Linting (SwiftLint) ==="

if $FIX; then
    swiftlint lint --fix || { echo "✗ SwiftLint fix failed" >&2; exit 1; }
else
    swiftlint lint --strict || { echo "✗ Linting failed" >&2; exit 1; }
fi

echo "✓ Linting checks passed"
exit 0
