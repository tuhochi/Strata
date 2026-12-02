#!/usr/bin/env bash
# Bootstrap an isolated maintenance environment, then run the resumable release pipeline.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
if [[ ${1:-} == --help || ${1:-} == -h ]]; then
  exec python3 "$ROOT/fork/pipeline.py" --help
fi
PYTHON=${STRATA_FORK_PYTHON:-$HOME/.cache/strata-fork/maintenance-venv/bin/python}
if [[ ! -x "$PYTHON" ]]; then
  python3 -m venv "$(dirname "$(dirname "$PYTHON")")"
fi
"$PYTHON" -m pip install --disable-pip-version-check -r "$ROOT/terminal/requirements.txt" \
  -r "$ROOT/terminal/requirements-dev.txt" -r "$ROOT/terminal/requirements-build.txt" 'jsonschema>=4.23,<5'
exec "$PYTHON" "$ROOT/fork/pipeline.py" "$@"
