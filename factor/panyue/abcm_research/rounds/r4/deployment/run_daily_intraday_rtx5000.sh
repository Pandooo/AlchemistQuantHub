#!/usr/bin/env bash
# asset002: run directly on the physical two-local-RTX-PRO-5000 host.
set -euo pipefail
SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
export AQH_R4_EXECUTION_PLANE=rtx5000
export AQH_R4_EXPECTED_GPU_PATTERN='(RTX.*PRO.*5000|5000.*PRO)'
# 5000 Pro 是独立物理机/Blackwell ABI，禁止误用 Lakebase 上为 H20 Pod
# 构建的共享 venv。允许运维者显式覆盖，但默认只接受该机本地冻结环境。
export PY_BIN=${PY_BIN:-/root/.venvs/aqh-rtx5000/bin/python}
exec "$SCRIPT_DIR/run_daily_intraday_plane.sh" "$@"
