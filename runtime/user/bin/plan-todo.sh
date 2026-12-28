#!/usr/bin/env bash
# Usage: plan-todo.sh
set -euo pipefail

SCRIPT_DIR="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")"

python3 "$SCRIPT_DIR/../lib/todotxt.py"
