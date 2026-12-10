#!/usr/bin/env bash
set -uo pipefail

RUN_DIR=${1:-}
MODE=${2:-all}
SUSPENDED_COORDINATOR_PID=${US_ABCM_SUSPENDED_COORDINATOR_PID:-}
RESEARCH_REL=factor/panyue/us_abcm_research
STATE_DIR=
STATE_INITIALIZED=0
ORIGINAL_COORDINATOR_STARTTIME=

pid_starttime() {
  local pid=$1
  awk '{print $22}' "/proc/${pid}/stat" 2>/dev/null
}

coordinator_identity_matches() {
  local pid=${SUSPENDED_COORDINATOR_PID}
  local token expected=
  local run_arg= mode_arg=
  local script_count=0 run_count=0 mode_count=0
  local current_starttime
  [[ "${pid}" =~ ^[1-9][0-9]*$ ]] || return 1
  [[ -n "${RUN_DIR}" && -n "${ORIGINAL_COORDINATOR_STARTTIME}" ]] || return 1
  kill -0 "${pid}" 2>/dev/null || return 1
  current_starttime=$(pid_starttime "${pid}") || return 1
  [[ "${current_starttime}" == "${ORIGINAL_COORDINATOR_STARTTIME}" ]] || return 1
  while IFS= read -r -d '' token; do
    if [[ "${expected}" == "run" ]]; then
      run_arg=${token}
      ((run_count += 1))
      expected=
      continue
    fi
    if [[ "${expected}" == "mode" ]]; then
      mode_arg=${token}
      ((mode_count += 1))
      expected=
      continue
    fi
    case "${token}" in
      "${RESEARCH_REL}/cloud_deploy/run_r2_backtest.py")
        ((script_count += 1))
        ;;
      --run-dir)
        expected=run
        ;;
      --mode)
        expected=mode
        ;;
    esac
  done < "/proc/${pid}/cmdline"
  [[ -z "${expected}" \
     && ${script_count} -eq 1 \
     && ${run_count} -eq 1 \
     && ${mode_count} -eq 1 \
     && "${run_arg}" == "${RUN_DIR}" \
     && "${mode_arg}" == "all" ]]
}

resume_original_coordinator() {
  local state
  [[ -n "${SUSPENDED_COORDINATOR_PID}" ]] || return 0
  coordinator_identity_matches || return 0
  state=$(ps -o stat= -p "${SUSPENDED_COORDINATOR_PID}" 2>/dev/null || true)
  if [[ "${state}" == T* ]]; then
    kill -CONT "${SUSPENDED_COORDINATOR_PID}" 2>/dev/null || true
  fi
}

on_exit() {
  local rc=$?
  trap - EXIT INT TERM HUP
  if [[ ${STATE_INITIALIZED} -eq 1 && -n "${STATE_DIR}" ]]; then
    printf '%s\n' "${rc}" > "${STATE_DIR}/master.exitcode"
  fi
  resume_original_coordinator
  exit "${rc}"
}

if [[ "${SUSPENDED_COORDINATOR_PID}" =~ ^[1-9][0-9]*$ \
      && -r "/proc/${SUSPENDED_COORDINATOR_PID}/stat" ]]; then
  ORIGINAL_COORDINATOR_STARTTIME=$(pid_starttime "${SUSPENDED_COORDINATOR_PID}")
fi
trap on_exit EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP

if [[ $# -lt 1 || $# -gt 2 ]]; then
  echo "usage: $0 RUN_DIR [all|monthly|weekly]" >&2
  exit 2
fi
case "${MODE}" in
  all|monthly|weekly) ;;
  *)
    echo "invalid mode: ${MODE}" >&2
    exit 2
    ;;
esac
if [[ -n "${SUSPENDED_COORDINATOR_PID}" ]]; then
  [[ "${MODE}" != "all" ]] || {
    echo "suspended coordinator guard is only valid for single-mode runs" >&2
    exit 2
  }
  [[ "${SUSPENDED_COORDINATOR_PID}" =~ ^[1-9][0-9]*$ ]] || {
    echo "invalid suspended coordinator pid" >&2
    exit 2
  }
fi

PROJECT_ROOT=${AQH_PROJECT_ROOT:-/lakebase/panyue/aqh}
PYTHON_BIN=${AQH_CPU_PYTHON:-/root/.venvs/aqh-cpu/bin/python}
ROUND_DIR=${PROJECT_ROOT}/${RESEARCH_REL}/rounds/r2
FORMAL=${ROUND_DIR}/results/formal_factor.parquet
FORMAL_META=${ROUND_DIR}/results/formal_factor.meta.json
MATRIX_ROOT=${AQH_MATRIX_ROOT:-/lakebase/panyue/aqh-data/matrix}
SEED_TASK_ROOT=${US_ABCM_BACKTEST_SEED_TASK_ROOT:-}

json_scalar() {
  "${PYTHON_BIN}" -c '
import json
import sys
with open(sys.argv[1], encoding="utf-8") as stream:
    value = json.load(stream).get(sys.argv[2])
print("" if value is None else value)
' "$1" "$2"
}

latest_mode_event() {
  "${PYTHON_BIN}" -c '
import json
import sys
latest = None
with open(sys.argv[1], encoding="utf-8") as stream:
    for line in stream:
        event = json.loads(line)
        if event.get("phase") in {"monthly", "weekly"}:
            latest = (str(event.get("phase", "")), str(event.get("event", "")))
print("" if latest is None else "\t".join(latest))
' "$1"
}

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
  echo "[us-abcm-backtest] full run already complete: ${RUN_DIR}"
  exit 0
fi
if [[ -f "${STATE_DIR}/_SUCCESS.json" ]]; then
  echo "[us-abcm-backtest] coordinator already complete: ${STATE_DIR}"
  exit 0
fi

command -v flock >/dev/null 2>&1 || {
  echo "flock is required for coordinator isolation" >&2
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

if [[ -n "${SUSPENDED_COORDINATOR_PID}" ]]; then
  coordinator_identity_matches || {
    echo "suspended coordinator identity mismatch" >&2
    exit 2
  }
  coordinator_state=$(ps -o stat= -p "${SUSPENDED_COORDINATOR_PID}")
  [[ "${coordinator_state}" == T* ]] || {
    echo "original coordinator is not stopped" >&2
    exit 2
  }
  ROOT_PROGRESS=${RUN_DIR}/progress.jsonl
  [[ -f "${ROOT_PROGRESS}" ]] || {
    echo "root progress log is missing" >&2
    exit 2
  }
  last_mode_event=$(latest_mode_event "${ROOT_PROGRESS}") || {
    echo "root progress log is not valid JSONL" >&2
    exit 2
  }
  [[ "${last_mode_event}" == $'monthly\tbranch_start' ]] || {
    echo "original coordinator is not in the monthly branch" >&2
    exit 2
  }
  weekly_running=0
  while IFS= read -r weekly_running_marker; do
    [[ -n "${weekly_running_marker}" ]] || continue
    weekly_status=$(json_scalar "${weekly_running_marker}" status) || {
      echo "weekly RUNNING marker is invalid JSON" >&2
      exit 2
    }
    if [[ "${weekly_status}" == "RUNNING" ]]; then
      weekly_running=1
      break
    fi
  done < <(
    find "${RUN_DIR}/tasks/weekly" -type f -name '_RUNNING.json' \
      -print 2>/dev/null
  )
  if [[ ${weekly_running} -ne 0 ]]; then
    echo "a weekly task is already marked RUNNING" >&2
    exit 2
  fi
  MONTHLY_GROUP0=${RUN_DIR}/tasks/monthly/group_0
  if [[ ! -f "${MONTHLY_GROUP0}/_SUCCESS.json" ]]; then
    [[ -f "${MONTHLY_GROUP0}/_RUNNING.json" ]] || {
      echo "monthly group_0 has neither RUNNING nor SUCCESS marker" >&2
      exit 2
    }
    monthly_status=$(json_scalar "${MONTHLY_GROUP0}/_RUNNING.json" status) || {
      echo "monthly group_0 RUNNING marker is invalid JSON" >&2
      exit 2
    }
    monthly_worker_pid=$(json_scalar "${MONTHLY_GROUP0}/_RUNNING.json" pid) || {
      echo "monthly group_0 RUNNING marker has no pid" >&2
      exit 2
    }
    [[ "${monthly_status}" == "RUNNING" \
       && "${monthly_worker_pid}" =~ ^[1-9][0-9]*$ \
       && -r "/proc/${monthly_worker_pid}/stat" ]] || {
      echo "monthly group_0 worker identity is invalid" >&2
      exit 2
    }
    monthly_worker_parent=$(ps -o ppid= -p "${monthly_worker_pid}" | tr -d ' ')
    [[ "${monthly_worker_parent}" == "${SUSPENDED_COORDINATOR_PID}" ]] || {
      echo "monthly group_0 worker is not owned by the suspended coordinator" >&2
      exit 2
    }
    cpu_before=$(awk '{print $14 + $15}' "/proc/${monthly_worker_pid}/stat")
    sleep 2
    if [[ ! -f "${MONTHLY_GROUP0}/_SUCCESS.json" ]]; then
      [[ -r "/proc/${monthly_worker_pid}/stat" ]] || {
        echo "monthly worker exited without a success marker" >&2
        exit 2
      }
      cpu_after=$(awk '{print $14 + $15}' "/proc/${monthly_worker_pid}/stat")
      ((cpu_after > cpu_before)) || {
        echo "monthly worker CPU time did not advance while coordinator was stopped" >&2
        exit 2
      }
    fi
  fi
fi

if [[ -e "${STATE_DIR}/master.pid" || -e "${STATE_DIR}/master.exitcode" ]]; then
  echo "coordinator state already exists; refusing to overwrite: ${STATE_DIR}" >&2
  exit 4
fi
printf '%s\n' "$$" > "${STATE_DIR}/master.pid"
printf '%s\n' "255" > "${STATE_DIR}/master.exitcode"
STATE_INITIALIZED=1

export PYTHONPATH=${PROJECT_ROOT}
export OMP_NUM_THREADS=1
export OPENBLAS_NUM_THREADS=1
export MKL_NUM_THREADS=1
export NUMEXPR_NUM_THREADS=1
export ARROW_NUM_THREADS=1

cd "${PROJECT_ROOT}" || exit 2
extra_args=()
if [[ -n "${SEED_TASK_ROOT}" ]]; then
  if [[ ! -d "${SEED_TASK_ROOT}" ]]; then
    echo "seed task root not found: ${SEED_TASK_ROOT}" >&2
    exit 2
  fi
  extra_args+=(--seed-task-root "${SEED_TASK_ROOT}")
fi
"${PYTHON_BIN}" \
  "${RESEARCH_REL}/cloud_deploy/run_r2_backtest.py" \
  --formal "${FORMAL}" \
  --formal-meta "${FORMAL_META}" \
  --matrix-root "${MATRIX_ROOT}" \
  --round-dir "${ROUND_DIR}" \
  --run-dir "${RUN_DIR}" \
  --coordinator-state-dir "${STATE_DIR}" \
  --mode "${MODE}" \
  --max-workers 20 \
  "${extra_args[@]}"
rc=$?
exit "${rc}"
