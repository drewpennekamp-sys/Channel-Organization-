#!/usr/bin/env bash
# Run every quality gate. Usage: scripts/check.sh
set -euo pipefail
cd "$(dirname "$0")/.."
BIN=.venv/bin
"$BIN/ruff" check .
"$BIN/mypy"
"$BIN/pytest" -q
"$BIN/rcdrift" smoke
