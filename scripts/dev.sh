#!/usr/bin/env bash
# Set up a development environment and run the checks CI runs.
set -euo pipefail

cd "$(dirname "$0")/.."

python -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate

python -m pip install --upgrade pip
python -m pip install -e ".[dev]"

python -m compileall -q aether tests benchmarks
python -m unittest discover -s tests -t . -v
python benchmarks/run.py --quick

echo "ready: source .venv/bin/activate"
