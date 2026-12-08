#!/usr/bin/env bash
# scripts/security.sh - Security & dead-code checks for Swift
# Usage: ./scripts/security.sh [--verbose] [--help]

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$(dirname "$SCRIPT_DIR")")"

VERBOSE=false

while [[ $# -gt 0 ]]; do
    case $1 in
        --verbose)
            VERBOSE=true
            shift
            ;;
        --help)
            cat << EOF
Usage: $(basename "$0") [OPTIONS]

Run security and dead-code checks.

Division of labor:
  - Secret scanning (gitleaks + detect-secrets) runs in pre-commit.
  - SwiftLint's crash-safety/security rules run in lint.sh.
  - This script adds Periphery dead-code detection
    (install: brew install periphery).

OPTIONS:
    --verbose   Show detailed output
    --help      Display this help message

EXIT CODES:
    0           No issues found (or Periphery not installed; see below)
    1           Unused/dead code detected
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

echo "=== Security & Dead Code (Periphery) ==="

if ! command -v periphery &> /dev/null; then
    echo "Error: periphery is required (install with: brew install periphery)" >&2
    exit 2
fi

periphery scan --strict || { echo "✗ Periphery found unused code" >&2; exit 1; }

echo "✓ Security checks passed"
exit 0
