#!/usr/bin/env bash
set -Eeuo pipefail

if [[ $# -lt 2 || $# -gt 4 ]]; then
  echo "usage: $0 RUN_DIR OUTPUT_ROOT [all|monthly|weekly] [MAX_WORKERS]" >&2
  exit 2
fi

RUN_DIR=$1
OUTPUT_ROOT=$2
MODE=${3:-all}
MAX_WORKERS=${4:-5}
case "${MODE}" in
  all|monthly|weekly) ;;
  *)
    echo "invalid mode: ${MODE}" >&2
    exit 2
    ;;
esac
[[ "${MAX_WORKERS}" =~ ^[0-9]+$ ]] || {
  echo "MAX_WORKERS must be an integer" >&2
  exit 2
}
(( MAX_WORKERS >= 1 && MAX_WORKERS <= 5 )) || {
  echo "MAX_WORKERS must be within 1..5" >&2
  exit 2
}
[[ "${RUN_DIR}" == /* && "${OUTPUT_ROOT}" == /* ]] || {
  echo "RUN_DIR and OUTPUT_ROOT must be absolute paths" >&2
  exit 2
}

PROJECT_ROOT=${AQH_PROJECT_ROOT:-/lakebase/panyue/aqh}
PYTHON_BIN=${AQH_CPU_PYTHON:-/root/.venvs/aqh-cpu/bin/python}
MATRIX_ROOT=${AQH_MATRIX_ROOT:-/lakebase/panyue/aqh-data/matrix}
RESEARCH_REL=factor/panyue/us_abcm_research
ROUND_DIR=${PROJECT_ROOT}/${RESEARCH_REL}/rounds/r2
FORMAL=${ROUND_DIR}/results/formal_factor.parquet
FORMAL_META=${ROUND_DIR}/results/formal_factor.meta.json
LEGACY_OUTPUT_ROOT=${ROUND_DIR}/backtests

case "${OUTPUT_ROOT}/" in
  "${LEGACY_OUTPUT_ROOT}/"*)
    echo "OUTPUT_ROOT must not reuse or nest under legacy rounds/r2/backtests" >&2
    exit 2
    ;;
esac
case "${LEGACY_OUTPUT_ROOT}/" in
  "${OUTPUT_ROOT}/"*)
    echo "OUTPUT_ROOT must not contain legacy rounds/r2/backtests" >&2
    exit 2
    ;;
esac
[[ ! -L "${RUN_DIR}" && ! -L "${OUTPUT_ROOT}" ]] || {
  echo "RUN_DIR and OUTPUT_ROOT must not be symlinks" >&2
  exit 2
}
[[ -x "${PYTHON_BIN}" ]] || {
  echo "python is not executable: ${PYTHON_BIN}" >&2
  exit 2
}
[[ -f "${FORMAL}" && -f "${FORMAL_META}" ]] || {
  echo "formal artifacts are missing" >&2
  exit 2
}

# NON_PIT_ORACLE_10D 永不继承旧 coordinator、task marker 或恢复信号。
unset US_ABCM_BACKTEST_SEED_TASK_ROOT
unset US_ABCM_SUSPENDED_COORDINATOR_PID

mkdir -p "${RUN_DIR}"
if [[ "${MODE}" == "all" ]]; then
  STATE_DIR=${RUN_DIR}
else
  COORDINATOR_ROOT=${RUN_DIR}/coordinators
  [[ ! -L "${COORDINATOR_ROOT}" ]] || {
    echo "coordinator state root must not be a symlink" >&2
    exit 2
  }
  mkdir -p "${COORDINATOR_ROOT}"
  STATE_DIR=${COORDINATOR_ROOT}/${MODE}
  [[ ! -L "${STATE_DIR}" ]] || {
    echo "coordinator state directory must not be a symlink" >&2
    exit 2
  }
  mkdir -p "${STATE_DIR}"
fi

if [[ -f "${RUN_DIR}/_SUCCESS.json" ]]; then
  echo "[us-abcm-non-pit-oracle-10d] run already complete: ${RUN_DIR}"
  exit 0
fi
if [[ -f "${STATE_DIR}/_SUCCESS.json" ]]; then
  echo "[us-abcm-non-pit-oracle-10d] coordinator already complete: ${STATE_DIR}"
  exit 0
fi

command -v flock >/dev/null 2>&1 || {
  echo "flock is required" >&2
  exit 2
}
LOCK_PATH=${STATE_DIR}/coordinator.lock
[[ ! -L "${LOCK_PATH}" ]] || {
  echo "coordinator lock must not be a symlink" >&2
  exit 2
}
exec 9>>"${LOCK_PATH}"
if ! flock -n 9; then
  echo "coordinator is already active: ${STATE_DIR}" >&2
  exit 3
fi

if [[ -e "${STATE_DIR}/master.pid" || -e "${STATE_DIR}/master.exitcode" ]]; then
  echo "coordinator evidence already exists; use a fresh RUN_DIR: ${STATE_DIR}" >&2
  exit 4
fi
printf '%s\n' "$$" > "${STATE_DIR}/master.pid"
printf '%s\n' 255 > "${STATE_DIR}/master.exitcode"

on_exit() {
  local rc=$?
  trap - EXIT INT TERM HUP
  printf '%s\n' "${rc}" > "${STATE_DIR}/master.exitcode"
  exit "${rc}"
}
trap on_exit EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP

export PYTHONPATH=${PROJECT_ROOT}
export PYTHONUNBUFFERED=1
export PYTHONHASHSEED=0
export OMP_NUM_THREADS=1
export OPENBLAS_NUM_THREADS=1
export MKL_NUM_THREADS=1
export NUMEXPR_NUM_THREADS=1
export ARROW_NUM_THREADS=1

args=(
  --formal "${FORMAL}"
  --formal-meta "${FORMAL_META}"
  --matrix-root "${MATRIX_ROOT}"
  --output-root "${OUTPUT_ROOT}"
  --run-dir "${RUN_DIR}"
  --mode "${MODE}"
  --max-workers "${MAX_WORKERS}"
)
if [[ "${MODE}" != "all" ]]; then
  args+=(--coordinator-state-dir "${STATE_DIR}")
fi

cd "${PROJECT_ROOT}"
"${PYTHON_BIN}" "${RESEARCH_REL}/cloud_deploy/run_r2_backtest.py" "${args[@]}"
