#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/lab_guard.sh
require_lab_shell "lab_reset.sh"
python -I -B scripts/lab_guard.py lab_reset.sh --reset
