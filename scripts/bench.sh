#!/usr/bin/env bash
# Run the full benchmark suite and show the headline table.
set -euo pipefail

cd "$(dirname "$0")/.."

python benchmarks/run.py "$@"
echo
echo "results: benchmarks/results.md"
