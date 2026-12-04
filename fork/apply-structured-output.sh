#!/bin/sh
# Apply the independently exported schema fix to either supported source layout.
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
exec "${STRATA_FORK_PYTHON:-python3}" "$ROOT/fork/structured_patch.py" "$@"
