#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

python benchmark_node2vec.py --workers-set 1,8 --small-repeats 7 --large-repeats 2 "$@"
