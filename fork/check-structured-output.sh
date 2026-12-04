#!/bin/sh
# Portable regression gate for both upstream source layouts. No model is started.
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
if [ -d "$ROOT/terminal/serve" ]; then ROOT="$ROOT/terminal"; fi
cd "$ROOT"
export PYTHONDONTWRITEBYTECODE=1
STRATA_TOOL_MASK_STRICT=0 "${STRATA_FORK_PYTHON:-python3}" -m unittest serve.test_structured serve.test_monitor
STRATA_TOOL_MASK_STRICT=1 exec "${STRATA_FORK_PYTHON:-python3}" -m unittest serve.test_vision_json_mask serve.test_format_trace serve.test_constrain serve.test_tool_name_constraint
