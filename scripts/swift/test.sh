#!/usr/bin/env bash
# scripts/test.sh - Run Swift tests
# Usage: ./scripts/test.sh [--coverage] [--verbose] [--help]

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$(dirname "$SCRIPT_DIR")")"

COVERAGE=false
VERBOSE=false
THRESHOLD=90

while [[ $# -gt 0 ]]; do
    case $1 in
        --coverage)
            COVERAGE=true
            shift
            ;;
        --verbose)
            VERBOSE=true
            shift
            ;;
        --help)
            cat << EOF
Usage: $(basename "$0") [OPTIONS]

Run Swift tests (XCTest via swift test).

OPTIONS:
    --coverage  Enforce >=${THRESHOLD}% line coverage via llvm-cov data
    --verbose   Show detailed output
    --help      Display this help message

EXIT CODES:
    0           All tests passed (and coverage met, with --coverage)
    1           Test failures or coverage below threshold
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

echo "=== Running Tests (swift test) ==="

swift test --enable-code-coverage || { echo "✗ Tests failed" >&2; exit 1; }

if $COVERAGE; then
    # swift test emits llvm-cov export JSON; --show-codecov-path points
    # at it without re-running the suite.
    CODECOV_JSON="$(swift test --show-codecov-path)"
    python3 - "$CODECOV_JSON" "$THRESHOLD" << 'PYEOF' || exit 1
import json
import sys

path, threshold = sys.argv[1], float(sys.argv[2])
with open(path, encoding="utf-8") as handle:
    coverage = json.load(handle)["data"][0]

# SwiftPM includes its generated XCTest runner and the tests themselves in the
# total. Measure production sources only; exclude only the isolated watchOS
# process entry point, which cannot execute in the macOS-hosted test process.
source_files = [
    source_file
    for source_file in coverage["files"]
    if "/Sources/" in source_file["filename"]
    and not source_file["filename"].endswith("/WavelengthGoblinEntryPoint.swift")
]
covered = sum(source_file["summary"]["lines"]["covered"] for source_file in source_files)
count = sum(source_file["summary"]["lines"]["count"] for source_file in source_files)
percent = (covered / count * 100) if count else 0
print(f"Production line coverage: {percent:.2f}% (threshold: {threshold:.0f}%)")
for source_file in source_files:
    file_percent = source_file["summary"]["lines"]["percent"]
    print(f"  {file_percent:6.2f}%  {source_file['filename']}")
sys.exit(0 if percent >= threshold else 1)
PYEOF
fi

echo "✓ Tests passed"
exit 0
