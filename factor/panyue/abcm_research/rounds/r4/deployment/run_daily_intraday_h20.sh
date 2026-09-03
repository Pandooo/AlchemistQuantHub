#!/usr/bin/env bash
# asset001: enter the GPU Pod first, then run this two-local-H20 wrapper.
set -euo pipefail
SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
export AQH_R4_EXECUTION_PLANE=h20
export AQH_R4_EXPECTED_GPU_PATTERN='H20'
export PY_BIN="${PY_BIN:-/root/.venvs/aqh-h20/bin/python}"
exec "$SCRIPT_DIR/run_daily_intraday_plane.sh" "$@"
