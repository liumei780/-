#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
args=(compose --env-file "${1:-.env}")
if [ -n "${2:-}" ]; then args+=(-p "$2"); fi
docker "${args[@]}" --profile app run --rm -T --no-deps mysql-replica-init
