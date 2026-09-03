#!/usr/bin/env bash
# R4 dedicated Stage-2 GPU plane: Stage-1 consolidation, read-only R3 label
# inheritance, and four mutually exclusive H20 LONG inference workers.
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "$(cd "$SCRIPT_DIR/../../../../../.." && pwd)"

: "${AQH_R4_LAUNCH_ID:?set the completed R4 Daily/Intraday launch id}"
LAUNCH_ID=$AQH_R4_LAUNCH_ID
[[ "$LAUNCH_ID" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{7,79}$ ]] || {
  echo "[r4-post-h20] invalid AQH_R4_LAUNCH_ID" >&2
  exit 2
}

if [[ -n "${PY_BIN:-}" ]]; then
  PY=$PY_BIN
elif [[ -x /root/.venvs/aqh-h20/bin/python ]]; then
  PY=/root/.venvs/aqh-h20/bin/python
elif [[ -x /environment/miniconda3/bin/python ]]; then
  PY=/environment/miniconda3/bin/python
elif [[ -x .venv/bin/python3 ]]; then
  PY=.venv/bin/python3
else
  PY=$(command -v python3 || true)
fi
[[ -n "$PY" && -x "$PY" ]] || {
  echo "[r4-post-h20] Python runtime is not executable: $PY" >&2
  exit 2
}

EXP=factor/panyue/abcm_research/exploration
ROUND=factor/panyue/abcm_research/rounds/r4
R3_ROUND=factor/panyue/abcm_research/rounds/r3
POST=$EXP/postprocess_r3.py
COORD=$ROUND/deployment/r4_four_gpu_schedule.py
FINAL_GATE=$ROUND/deployment/r4_stage2_gate.py
FINAL_GATE_OUTPUT=$ROUND/results/stage2_gate.json
LOG=$ROUND/logs/postprocess_h20_${LAUNCH_ID}
BENCHMARK_ROOT=$ROUND/results/gpu_benchmark/$LAUNCH_ID
DAILY_PLAN=$BENCHMARK_ROOT/daily/plan.json
INTRADAY_PLAN=$BENCHMARK_ROOT/intraday/plan.json
INTERNAL_YEARS=2017-2026
FORMAL_YEARS=2018-2026

export AQH_COMPAT_DIR="$PWD/$EXP/runtime/aliyuncs"
export PYTHONPATH="$AQH_COMPAT_DIR:$PWD${PYTHONPATH:+:$PYTHONPATH}"
unset AQH_FACTOR_ROUND_DIR

atomic_scalar() {
  local value=$1 target=$2 tmp
  tmp="${target}.tmp.$$"
  printf '%s\n' "$value" > "$tmp"
  mv "$tmp" "$target"
}

LAUNCH_FILE=$ROUND/run_r4_postprocess_h20.launch_id
H20_EXITCODE=$ROUND/run_r4_postprocess_h20.exitcode
ECS_LAUNCH_FILE=$ROUND/run_r4_postprocess_ecs.launch_id
ECS_EXITCODE=$ROUND/run_r4_postprocess_ecs.exitcode
SHARED_ROOT=${AQH_R4_STAGE2_LOCK_PROBE_ROOT:-$ROUND}
SHARED_LOCK=$SHARED_ROOT/.r4_stage2_phase.lock
SHARED_OWNER=$SHARED_LOCK/owner.json
SHARED_PHASE=h20
SHARED_HELD=0
SHARED_TOKEN=""
MASTER_STATE_STARTED=0
IDEMPOTENT_CANDIDATE=0
IDEMPOTENT_CONFIRMED=0
ACTIVE_RECORDS=()

runtime_hostname() {
  if [[ "${AQH_R4_STAGE2_LOCK_PROBE:-0}" == 1 && -n "${AQH_R4_STAGE2_PROBE_HOST:-}" ]]; then
    printf '%s\n' "$AQH_R4_STAGE2_PROBE_HOST"
    return
  fi
  "$PY" -c 'import socket; print(socket.gethostname())'
}

runtime_boot_id() {
  if [[ "${AQH_R4_STAGE2_LOCK_PROBE:-0}" == 1 && -n "${AQH_R4_STAGE2_PROBE_BOOT_ID:-}" ]]; then
    printf '%s\n' "$AQH_R4_STAGE2_PROBE_BOOT_ID"
    return
  fi
  "$PY" - <<'PY'
import hashlib
import pathlib
import subprocess

linux = pathlib.Path("/proc/sys/kernel/random/boot_id")
if linux.is_file():
    value = linux.read_text(encoding="utf-8").strip()
else:
    value = subprocess.check_output(
        ["sysctl", "-n", "kern.boottime"], text=True
    ).strip()
if not value:
    raise RuntimeError("empty boot identity")
print(hashlib.sha256(value.encode("utf-8")).hexdigest())
PY
}

pid_start_identity() {
  if [[ "${AQH_R4_STAGE2_LOCK_PROBE:-0}" == 1 && -n "${AQH_R4_STAGE2_PROBE_PID_START:-}" ]]; then
    printf '%s\n' "$AQH_R4_STAGE2_PROBE_PID_START"
    return
  fi
  "$PY" - "$1" <<'PY'
import hashlib
import pathlib
import subprocess
import sys

pid = int(sys.argv[1])
stat_path = pathlib.Path(f"/proc/{pid}/stat")
if stat_path.is_file():
    text = stat_path.read_text(encoding="utf-8")
    end = text.rfind(")")
    if end < 0:
        raise RuntimeError("malformed proc stat")
    fields = text[end + 2 :].split()
    if len(fields) <= 19:
        raise RuntimeError("short proc stat")
    raw = f"linux:{fields[19]}"
else:
    raw = subprocess.check_output(
        ["ps", "-o", "lstart=", "-p", str(pid)], text=True
    ).strip()
    if not raw:
        raise RuntimeError("missing process start identity")
print(hashlib.sha256(raw.encode("utf-8")).hexdigest())
PY
}

CURRENT_HOST=$(runtime_hostname)
CURRENT_BOOT_ID=$(runtime_boot_id)
CURRENT_PID_START=$(pid_start_identity "$$")

inspect_shared_owner() {
  "$PY" - "$SHARED_OWNER" "$CURRENT_HOST" "$CURRENT_BOOT_ID" <<'PY'
import hashlib
import json
import os
import pathlib
import subprocess
import sys

owner_path = pathlib.Path(sys.argv[1])
current_host, current_boot = sys.argv[2:4]
try:
    payload = json.loads(owner_path.read_text(encoding="utf-8"))
except Exception as exc:
    print(f"ambiguous shared owner: {exc}", file=sys.stderr)
    raise SystemExit(43)
required = {
    "schema", "token", "launch_id", "phase", "hostname", "boot_id",
    "pid", "pid_start", "started_at",
}
if (
    not isinstance(payload, dict)
    or not required.issubset(payload)
    or payload.get("schema") != "aqh.abcm.r4.stage2_owner.v1"
    or not isinstance(payload.get("token"), str)
    or len(payload["token"]) < 16
    or not isinstance(payload.get("pid"), int)
    or payload["pid"] <= 1
    or not isinstance(payload.get("pid_start"), str)
):
    print("ambiguous shared owner schema", file=sys.stderr)
    raise SystemExit(43)
if payload["hostname"] != current_host:
    print("cross-host shared owner; refusing stale inference", file=sys.stderr)
    raise SystemExit(41)
if payload["boot_id"] != current_boot:
    print("same hostname but different boot identity; refusing cleanup", file=sys.stderr)
    raise SystemExit(42)

def process_start(pid: int) -> str | None:
    probe_start = os.environ.get("AQH_R4_STAGE2_PROBE_PID_START")
    if probe_start:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return None
        except PermissionError:
            raise SystemExit(44)
        return probe_start
    stat_path = pathlib.Path(f"/proc/{pid}/stat")
    try:
        if stat_path.is_file():
            text = stat_path.read_text(encoding="utf-8")
            end = text.rfind(")")
            fields = text[end + 2 :].split()
            raw = f"linux:{fields[19]}"
        else:
            raw = subprocess.check_output(
                ["ps", "-o", "lstart=", "-p", str(pid)],
                text=True,
                stderr=subprocess.DEVNULL,
            ).strip()
            if not raw:
                return None
    except (FileNotFoundError, ProcessLookupError, subprocess.CalledProcessError):
        return None
    except PermissionError:
        raise SystemExit(44)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()

actual = process_start(payload["pid"])
if actual is None or actual != payload["pid_start"]:
    print(payload["token"])
    raise SystemExit(20)
print("shared owner is still live", file=sys.stderr)
raise SystemExit(40)
PY
}

write_shared_owner() {
  if [[ "${AQH_R4_STAGE2_LOCK_PROBE:-0}" == 1 \
        && "${AQH_R4_STAGE2_LOCK_PROBE_FAIL_OWNER_WRITE:-0}" == 1 ]]; then
    printf '%s\n' injected-owner-write-failure > "$SHARED_LOCK/.owner.json.tmp.$$"
    return 66
  fi
  "$PY" - "$SHARED_OWNER" "$SHARED_TOKEN" "$LAUNCH_ID" "$SHARED_PHASE" \
    "$CURRENT_HOST" "$CURRENT_BOOT_ID" "$$" "$CURRENT_PID_START" <<'PY'
import datetime
import json
import os
import pathlib
import sys

path = pathlib.Path(sys.argv[1])
payload = {
    "schema": "aqh.abcm.r4.stage2_owner.v1",
    "token": sys.argv[2],
    "launch_id": sys.argv[3],
    "phase": sys.argv[4],
    "hostname": sys.argv[5],
    "boot_id": sys.argv[6],
    "pid": int(sys.argv[7]),
    "pid_start": sys.argv[8],
    "started_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
}
temp = path.with_name(f".owner.json.tmp.{sys.argv[7]}")
temp.write_bytes(json.dumps(payload, sort_keys=True, indent=2).encode("utf-8"))
os.replace(temp, path)
PY
}

rollback_new_shared_claim() {
  local rc
  "$PY" - "$SHARED_LOCK" "$SHARED_TOKEN" "$$" <<'PY'
import json
import pathlib
import sys

lock = pathlib.Path(sys.argv[1])
token = sys.argv[2]
pid = sys.argv[3]
for path in list(lock.iterdir()):
    if path.name == "owner.json":
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("token") != token or payload.get("pid") != int(pid):
            raise RuntimeError("new shared owner changed; refusing rollback")
    elif path.name != f".owner.json.tmp.{pid}":
        raise RuntimeError("new shared claim contains foreign entry")
for path in list(lock.iterdir()):
    path.unlink()
lock.rmdir()
PY
  rc=$?
  (( rc != 0 )) || SHARED_HELD=0
  return "$rc"
}

acquire_shared_phase_lock() {
  local attempt inspect_rc stale_token quarantine write_rc rollback_rc
  mkdir -p "$SHARED_ROOT"
  SHARED_TOKEN=$("$PY" -c 'import secrets; print(secrets.token_hex(24))')
  for attempt in 1 2 3; do
    if mkdir "$SHARED_LOCK" 2>/dev/null; then
      SHARED_HELD=1
      set +e
      write_shared_owner
      write_rc=$?
      set -e
      if (( write_rc != 0 )); then
        set +e
        rollback_new_shared_claim
        rollback_rc=$?
        set -e
        (( rollback_rc == 0 )) || echo "[r4-post-h20] failed to rollback owned incomplete shared claim; fail closed" >&2
        return 3
      fi
      return 0
    fi
    set +e
    stale_token=$(inspect_shared_owner)
    inspect_rc=$?
    set -e
    if (( inspect_rc != 20 )); then
      echo "[r4-post-h20] shared Stage-2 lock is live or ambiguous (rc=$inspect_rc)" >&2
      return 3
    fi
    quarantine=${SHARED_LOCK}.stale.$(date +%s).${stale_token:0:16}.$RANDOM
    if mv "$SHARED_LOCK" "$quarantine" 2>/dev/null; then
      echo "[r4-post-h20] quarantined strongly-proven same-host stale lock: $quarantine" >&2
    fi
  done
  echo "[r4-post-h20] failed to atomically claim shared Stage-2 lock" >&2
  return 3
}

release_shared_phase_lock() {
  local rc
  (( SHARED_HELD == 1 )) || return 0
  if [[ "${AQH_R4_STAGE2_LOCK_PROBE:-0}" == 1 \
        && "${AQH_R4_STAGE2_LOCK_PROBE_FAIL_OWNER_RELEASE:-0}" == 1 ]]; then
    printf '%s\n' injected-owner-release-failure > "$SHARED_LOCK/injected.foreign"
    return 65
  fi
  "$PY" - "$SHARED_LOCK" "$SHARED_TOKEN" "$LAUNCH_ID" "$SHARED_PHASE" \
    "$CURRENT_HOST" "$CURRENT_BOOT_ID" "$$" "$CURRENT_PID_START" <<'PY'
import json
import pathlib
import sys

lock = pathlib.Path(sys.argv[1])
owner = lock / "owner.json"
payload = json.loads(owner.read_text(encoding="utf-8"))
expected = {
    "token": sys.argv[2], "launch_id": sys.argv[3], "phase": sys.argv[4],
    "hostname": sys.argv[5], "boot_id": sys.argv[6], "pid": int(sys.argv[7]),
    "pid_start": sys.argv[8],
}
if any(payload.get(key) != value for key, value in expected.items()):
    raise RuntimeError("shared lock ownership changed; refusing release")
if {path.name for path in lock.iterdir()} != {"owner.json"}:
    raise RuntimeError("shared lock contains unexpected entries; refusing release")
owner.unlink()
lock.rmdir()
PY
  rc=$?
  (( rc != 0 )) || SHARED_HELD=0
  return "$rc"
}

write_failed_gate_report() {
  local phase=$1 failure_rc=$2
  "$PY" - "$FINAL_GATE_OUTPUT" "$LAUNCH_ID" "$H20_EXITCODE" "$phase" "$failure_rc" <<'PY'
import datetime
import json
import os
import pathlib
import sys

path = pathlib.Path(sys.argv[1])
payload = {
    "schema": "aqh.abcm.r4.stage2_gate.v3",
    "status": "FAILED",
    "round": "r4",
    "launch": {
        "launch_id": sys.argv[2],
        "h20_exitcode_path": str(pathlib.Path(sys.argv[3]).resolve()),
    },
    "failure": {
        "phase": sys.argv[4],
        "exit_code": int(sys.argv[5]),
        "wrapper": "h20",
        "recorded_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    },
}
path.parent.mkdir(parents=True, exist_ok=True)
temp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
temp.write_bytes(json.dumps(payload, sort_keys=True, indent=2).encode("utf-8"))
os.replace(temp, path)
PY
}

remove_active_pid() {
  local target=$1 record pid pgid start label
  local -a retained=()
  for record in "${ACTIVE_RECORDS[@]}"; do
    IFS='|' read -r pid pgid start label <<< "$record"
    [[ "$pid" == "$target" ]] || retained+=("$record")
  done
  ACTIVE_RECORDS=("${retained[@]}")
}

pgid_has_live_members() {
  local listing
  if [[ "${AQH_R4_STAGE2_LOCK_PROBE_FAIL_PGID_INSPECTION:-0}" == 1 ]]; then
    echo "[r4-post-h20] injected PGID inspection failure" >&2
    return 2
  fi
  if ! listing=$(ps -eo pgid=,stat=); then
    echo "[r4-post-h20] failed to inspect process groups" >&2
    return 2
  fi
  awk -v wanted="$1" '
    $1 == wanted && $2 !~ /^Z/ { found=1 }
    END { exit(found ? 0 : 1) }
  ' <<< "$listing"
}

reap_registered_leaders() {
  local record pid pgid start label
  for record in "${ACTIVE_RECORDS[@]}"; do
    IFS='|' read -r pid pgid start label <<< "$record"
    wait "$pid" 2>/dev/null || true
  done
  ACTIVE_RECORDS=()
}

bounded_terminate_children() {
  local record pid pgid expected_start label actual_start actual_pgid iteration alive pgid_rc
  local unsafe=0
  for record in "${ACTIVE_RECORDS[@]}"; do
    IFS='|' read -r pid pgid expected_start label <<< "$record"
    if kill -0 "$pid" 2>/dev/null; then
      actual_start=$(pid_start_identity "$pid" 2>/dev/null || true)
      actual_pgid=$(ps -o pgid= -p "$pid" 2>/dev/null | tr -d '[:space:]')
      if [[ "$actual_start" != "$expected_start" || "$actual_pgid" != "$pgid" ]]; then
        echo "[r4-post-h20] $label PID/PGID identity changed; refusing recycled-PID signal" >&2
        unsafe=1
        continue
      fi
    elif pgid_has_live_members "$pgid"; then
      :
    else
      pgid_rc=$?
      if (( pgid_rc == 1 )); then
        continue
      fi
      echo "[r4-post-h20] cannot prove PGID $pgid empty; refusing cleanup" >&2
      unsafe=1
      continue
    fi
    kill -TERM -- "-$pgid" 2>/dev/null || true
  done
  (( unsafe == 0 )) || return 1
  for iteration in {1..150}; do
    alive=0
    for record in "${ACTIVE_RECORDS[@]}"; do
      IFS='|' read -r pid pgid expected_start label <<< "$record"
      if pgid_has_live_members "$pgid"; then
        alive=$((alive + 1))
      else
        pgid_rc=$?
        if (( pgid_rc != 1 )); then
          echo "[r4-post-h20] cannot prove PGID $pgid state after TERM" >&2
          return 1
        fi
      fi
    done
    if (( alive == 0 )); then
      reap_registered_leaders
      return 0
    fi
    sleep 0.1
  done
  for record in "${ACTIVE_RECORDS[@]}"; do
    IFS='|' read -r pid pgid expected_start label <<< "$record"
    if kill -0 "$pid" 2>/dev/null; then
      actual_start=$(pid_start_identity "$pid" 2>/dev/null || true)
      actual_pgid=$(ps -o pgid= -p "$pid" 2>/dev/null | tr -d '[:space:]')
      [[ "$actual_start" == "$expected_start" && "$actual_pgid" == "$pgid" ]] || return 1
    elif pgid_has_live_members "$pgid"; then
      :
    else
      pgid_rc=$?
      if (( pgid_rc == 1 )); then
        continue
      fi
      echo "[r4-post-h20] cannot prove PGID $pgid empty before KILL" >&2
      return 1
    fi
    kill -KILL -- "-$pgid" 2>/dev/null || true
  done
  for iteration in {1..50}; do
    alive=0
    for record in "${ACTIVE_RECORDS[@]}"; do
      IFS='|' read -r pid pgid expected_start label <<< "$record"
      if pgid_has_live_members "$pgid"; then
        alive=$((alive + 1))
      else
        pgid_rc=$?
        if (( pgid_rc != 1 )); then
          echo "[r4-post-h20] cannot prove PGID $pgid state after KILL" >&2
          return 1
        fi
      fi
    done
    if (( alive == 0 )); then
      reap_registered_leaders
      return 0
    fi
    sleep 0.1
  done
  echo "[r4-post-h20] child termination exceeded bounded TERM/KILL window" >&2
  return 1
}
on_exit() {
  local rc=$? stop_rc release_rc=0 write_rc=0 invalidate_rc=0
  trap - EXIT INT TERM
  set +e
  bounded_terminate_children
  stop_rc=$?
  (( rc == 0 && stop_rc != 0 )) && rc=71
  if (( MASTER_STATE_STARTED == 1 )); then
    (( rc == 255 )) && rc=70
    atomic_scalar "$rc" "$H20_EXITCODE"
    write_rc=$?
    (( rc == 0 && write_rc != 0 )) && rc=72
    if (( rc != 0 )); then
      write_failed_gate_report h20-execution "$rc"
      invalidate_rc=$?
      if (( write_rc != 0 || invalidate_rc != 0 )); then
        echo "[r4-post-h20] failed to persist H20 failure invalidation; retaining shared lock" >&2
        stop_rc=1
      fi
    fi
  elif (( IDEMPOTENT_CANDIDATE == 1 && IDEMPOTENT_CONFIRMED == 0 && rc != 0 )); then
    atomic_scalar "$rc" "$H20_EXITCODE"
    write_rc=$?
    write_failed_gate_report h20-idempotent-revalidation "$rc"
    invalidate_rc=$?
    if (( write_rc != 0 || invalidate_rc != 0 )); then
      echo "[r4-post-h20] failed to persist stale-success invalidation; retaining shared lock" >&2
      stop_rc=1
      (( rc == 0 )) && rc=76
    fi
  fi
  if (( stop_rc == 0 )); then
    release_shared_phase_lock
    release_rc=$?
    if (( release_rc != 0 )); then
      (( rc == 0 )) && rc=73
      if (( MASTER_STATE_STARTED == 1 )); then
        atomic_scalar "$rc" "$H20_EXITCODE" || true
        write_failed_gate_report h20-lock-release "$rc" || true
      fi
    fi
  else
    echo "[r4-post-h20] retaining shared lock because a worker group could not be proven dead" >&2
  fi
  exit "$rc"
}
trap on_exit EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if [[ "${AQH_R4_STAGE2_LOCK_PROBE:-0}" == 1 ]]; then
  acquire_shared_phase_lock
  echo "[r4-post-h20] lock probe acquired $SHARED_LOCK"
  if [[ "${AQH_R4_STAGE2_LOCK_PROBE_FAIL_PGID_INSPECTION:-0}" == 1 ]]; then
    ACTIVE_RECORDS+=("999999999|999999999|probe|injected-pgid-inspection")
    exit 0
  fi
  if [[ "${AQH_R4_STAGE2_LOCK_PROBE_FAIL_STALE_SUCCESS:-0}" == 1 ]]; then
    H20_EXITCODE=$SHARED_ROOT/run_r4_postprocess_h20.exitcode
    FINAL_GATE_OUTPUT=$SHARED_ROOT/stage2_gate.json
    atomic_scalar 0 "$H20_EXITCODE"
    IDEMPOTENT_CANDIDATE=1
    IDEMPOTENT_CONFIRMED=0
    exit 67
  fi
  PROBE_SLEEP_PID=""
  probe_signal_exit() {
    local rc=$1
    [[ -z "$PROBE_SLEEP_PID" ]] || kill "$PROBE_SLEEP_PID" 2>/dev/null || true
    [[ -z "$PROBE_SLEEP_PID" ]] || wait "$PROBE_SLEEP_PID" 2>/dev/null || true
    exit "$rc"
  }
  trap 'probe_signal_exit 130' INT
  trap 'probe_signal_exit 143' TERM
  sleep "${AQH_R4_STAGE2_LOCK_PROBE_HOLD_SECONDS:-0}" &
  PROBE_SLEEP_PID=$!
  wait "$PROBE_SLEEP_PID"
  PROBE_SLEEP_PID=""
  exit 0
fi

command -v flock >/dev/null || {
  echo "[r4-post-h20] missing flock" >&2
  exit 2
}
command -v setsid >/dev/null || {
  echo "[r4-post-h20] missing setsid" >&2
  exit 2
}
exec 9>"$ROUND/run_r4_postprocess_h20.lock"
flock -n 9 || {
  echo "[r4-post-h20] another R4 H20 Stage-2 master holds the local lock" >&2
  exit 3
}
acquire_shared_phase_lock

if [[ -s "$LAUNCH_FILE" && "$(<"$LAUNCH_FILE")" != "$LAUNCH_ID" ]]; then
  echo "[r4-post-h20] launch identity drift in $LAUNCH_FILE" >&2
  exit 3
fi
if [[ -s "$LAUNCH_FILE" && "$(<"$LAUNCH_FILE")" == "$LAUNCH_ID" \
      && "$(cat "$H20_EXITCODE" 2>/dev/null || true)" == 0 ]]; then
  IDEMPOTENT_CANDIDATE=1
else
  MASTER_STATE_STARTED=1
  atomic_scalar "$LAUNCH_ID" "$LAUNCH_FILE"
  atomic_scalar "$$" "$ROUND/run_r4_postprocess_h20.pid"
  atomic_scalar 255 "$H20_EXITCODE"
fi
mkdir -p "$LOG"

EXPECTED_PROJECT_DATA_ROOT=${AQH_EXPECTED_PROJECT_DATA_ROOT:-/lakebase/panyue/aqh-data}
EXPECTED_RAW_ROOT=${AQH_EXPECTED_RAW_ROOT:-/lakebase/data/raw}
[[ -L .data ]] || {
  echo "[r4-post-h20] .data must be a Lakebase symlink" >&2
  exit 4
}
ACTUAL_PROJECT_DATA_ROOT=$(readlink -f .data)
EXPECTED_PROJECT_DATA_ROOT=$(readlink -f "$EXPECTED_PROJECT_DATA_ROOT")
ACTUAL_RAW_ROOT=$(readlink -f .data/raw)
EXPECTED_RAW_ROOT=$(readlink -f "$EXPECTED_RAW_ROOT")
[[ "$ACTUAL_PROJECT_DATA_ROOT" == "$EXPECTED_PROJECT_DATA_ROOT" ]] || {
  echo "[r4-post-h20] .data identity mismatch" >&2
  exit 4
}
[[ -L .data/raw && "$ACTUAL_RAW_ROOT" == "$EXPECTED_RAW_ROOT" ]] || {
  echo "[r4-post-h20] public raw identity mismatch" >&2
  exit 4
}

for plan in "$DAILY_PLAN" "$INTRADAY_PLAN"; do
  [[ -s "$plan" ]] || {
    echo "[r4-post-h20] missing launch-bound Stage-1 plan: $plan" >&2
    exit 4
  }
done
EXISTING_STAGE1_GATE=$ROUND/results/stage1_gate.json
[[ -s "$EXISTING_STAGE1_GATE" ]] || {
  echo "[r4-post-h20] missing completed Stage-1 gate" >&2
  exit 4
}
"$PY" - "$EXISTING_STAGE1_GATE" "$LAUNCH_ID" <<'PY'
import json
import pathlib
import sys

payload = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
expected = (sys.argv[2], "PASS", 150, 0, 300, 3)
actual = (
    payload.get("launch_id"), payload.get("status"),
    payload.get("checkpoint_count"), payload.get("resume_count"),
    payload.get("serving_total_count"), payload.get("formal_count"),
)
if actual != expected:
    raise RuntimeError(f"completed Stage-1 gate drift: {actual} != {expected}")
PY

# Re-run the authoritative exact-set gate against current artifacts and the
# launch-bound ownership plans; a historical PASS file alone is insufficient.
"$PY" "$COORD" stage1-gate --round-dir "$ROUND" \
  --launch-id "$LAUNCH_ID" --daily-plan "$DAILY_PLAN" \
  --intraday-plan "$INTRADAY_PLAN" \
  --output "$LOG/stage1_gate_recheck.json" \
  > "$LOG/stage1_gate_recheck.stdout.json"

verify_h20_completion() {
  "$PY" - "$FINAL_GATE" "$ROUND" "$POST" <<'PY'
import importlib.util
import json
import pathlib
import sys

gate_path = pathlib.Path(sys.argv[1])
round_dir = pathlib.Path(sys.argv[2]).resolve()
post_path = pathlib.Path(sys.argv[3]).resolve()
spec = importlib.util.spec_from_file_location("aqh_r4_stage2_h20_gate", gate_path)
if spec is None or spec.loader is None:
    raise RuntimeError(f"cannot load gate module: {gate_path}")
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)
post_sha = module._sha256_file(post_path)
stage1 = module._validate_stage1_consolidation(
    round_dir,
    module.FORMAL_CONTRACT,
    post_sha,
)
_, label_sha, _ = module._validate_label_reference(round_dir, post_sha)
long_chunks, target_count, _ = module._validate_long_chunks(
    round_dir,
    module.FORMAL_CONTRACT,
    post_sha,
)
actual = {
    "stage1_seed_scores": stage1["seed_score"],
    "stage1_path_ensembles": stage1["path_ensemble"],
    "stage1_manifests": stage1["manifest"],
    "label_reference_sha256": label_sha,
    "long_chunks": len(long_chunks),
    "long_targets": target_count,
}
expected = {
    "stage1_seed_scores": 15,
    "stage1_path_ensembles": 3,
    "stage1_manifests": 1,
    "label_reference_sha256": label_sha,
    "long_chunks": 1800,
    "long_targets": 150,
}
if actual != expected:
    raise RuntimeError(f"H20 completion count drift: {actual} != {expected}")
print(json.dumps(actual, sort_keys=True))
PY
}

# 历史 exit=0 只能在拿到跨主机共享锁之后接受。除 LONG 外，上面
# 已用当前 coordinator + 当前 launch plan 重跑 Stage-1 exact gate；
# 还必须通过 current final-gate 内部的 consolidation + R4 label reference +
# 1800 LONG raw exact-set 完整验收，任一失败均不得早退。
H20_REPAIR_REQUIRED=0
if [[ -s "$LAUNCH_FILE" && "$(<"$LAUNCH_FILE")" == "$LAUNCH_ID" \
      && "$(cat "$H20_EXITCODE" 2>/dev/null || true)" == 0 ]]; then
  set +e
  PYTHONDONTWRITEBYTECODE=1 "$PY" "$POST" verify-long-completion --round r4 \
    --paths weekly,daily,intraday --model-years "$INTERNAL_YEARS" \
    --seeds 990203,3407,1729,1447,42 \
    > "$LOG/idempotent_verify_long_completion.log" 2>&1
  existing_verify_rc=$?
  if (( existing_verify_rc == 0 )); then
    PYTHONDONTWRITEBYTECODE=1 verify_h20_completion \
      > "$LOG/idempotent_verify_h20_completion.log" 2>&1
    existing_verify_rc=$?
  fi
  set -e
  if (( existing_verify_rc == 0 )); then
    if [[ -s "$ECS_LAUNCH_FILE" && "$(<"$ECS_LAUNCH_FILE")" == "$LAUNCH_ID" \
          && "$(cat "$ECS_EXITCODE" 2>/dev/null || true)" == 0 ]]; then
      "$PY" "$FINAL_GATE" verify --round-dir "$ROUND" \
        --launch-id "$LAUNCH_ID" --h20-exitcode "$H20_EXITCODE" \
        > "$LOG/idempotent_verify_full_final_gate.log" 2>&1
    fi
    IDEMPOTENT_CONFIRMED=1
    echo "[r4-post-h20] PASS: launch $LAUNCH_ID already completed; current Stage-1/H20/full-final gates passed"
    exit 0
  fi
  H20_REPAIR_REQUIRED=1
  atomic_scalar "$$" "$ROUND/run_r4_postprocess_h20.pid"
  atomic_scalar 255 "$H20_EXITCODE"
  MASTER_STATE_STARTED=1
  IDEMPOTENT_CANDIDATE=0
  echo "[r4-post-h20] completed launch failed current-code H20 completion gate; entering owner repair chain" >&2
fi

# ECS 与 H20 持有同一个 Lakebase 原子阶段锁。在共享锁内再检查对端
# 持久状态；ECS 同 launch 一旦 RUNNING/PASS，禁止 H20 repair 改写
# 已被树阶段消费的 consolidation/label/LONG。
if [[ -s "$ECS_LAUNCH_FILE" && "$(<"$ECS_LAUNCH_FILE")" == "$LAUNCH_ID" ]]; then
  ecs_state=$(cat "$ECS_EXITCODE" 2>/dev/null || true)
  if [[ "$ecs_state" == 255 || "$ecs_state" == 0 ]]; then
    echo "[r4-post-h20] ECS for launch $LAUNCH_ID already started (exit=$ecs_state); refusing H20 writes" >&2
    exit 3
  fi
fi

mapfile -t GPU_INFO < <(
  nvidia-smi --query-gpu=index,name,uuid,memory.total --format=csv,noheader
)
[[ "${#GPU_INFO[@]}" == 2 ]] || {
  printf '%s\n' "${GPU_INFO[@]}" >&2
  exit 4
}
for line in "${GPU_INFO[@]}"; do
  [[ "$line" == *H20* ]] || {
    echo "[r4-post-h20] non-H20 device: $line" >&2
    exit 4
  }
done
printf '[r4-post-h20] GPU %s\n' "${GPU_INFO[@]}"
"$PY" -c 'import datetime, pathlib, os, sitecustomize; expected=(pathlib.Path(os.environ["AQH_COMPAT_DIR"])/"sitecustomize.py").resolve(); assert pathlib.Path(sitecustomize.__file__).resolve() == expected; assert datetime.UTC is datetime.timezone.utc; import numpy, pandas, pyarrow, torch; assert torch.cuda.is_available() and torch.cuda.device_count() == 2; print("runtime", numpy.__version__, pandas.__version__, pyarrow.__version__, torch.__version__)'

mapfile -t ACTIVE_CUDA_PIDS < <(
  nvidia-smi --query-compute-apps=pid --format=csv,noheader,nounits 2>/dev/null \
    | sed '/^[[:space:]]*$/d' | sort -u
)
if (( ${#ACTIVE_CUDA_PIDS[@]} > 0 )); then
  echo "[r4-post-h20] foreign CUDA processes present: ${ACTIVE_CUDA_PIDS[*]}" >&2
  exit 4
fi

STAGE1_ROOT=$ROUND/results/stage2_huayuan/stage1
R4_LABEL_ROOT=$ROUND/cache/postprocess_r4/labels/knn240_fwd10
CURRENT_POST_SHA=$(
  "$PY" - "$POST" <<'PY'
import hashlib
import pathlib
import sys

print(hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest())
PY
)
quarantine_stale_r4_derived_root() {
  local root=$1 label=$2 manifest=$1/manifest.json rc quarantine_parent destination
  [[ -e "$root" ]] || return 0
  set +e
  "$PY" - "$manifest" "$CURRENT_POST_SHA" <<'PY'
import json
import pathlib
import sys

path = pathlib.Path(sys.argv[1])
payload = json.loads(path.read_text(encoding="utf-8"))
raise SystemExit(0 if payload.get("postprocess_code_sha256") == sys.argv[2] else 1)
PY
  rc=$?
  set -e
  (( rc != 0 )) || return 0
  quarantine_parent=$ROUND/quarantine/postprocess_h20/$LAUNCH_ID
  mkdir -p "$quarantine_parent"
  destination=$quarantine_parent/${label}.stale-code.$(date +%s)-$$-$RANDOM
  [[ ! -e "$destination" ]] || {
    echo "[r4-post-h20] derived quarantine destination exists: $destination" >&2
    return 5
  }
  mv "$root" "$destination"
  echo "[r4-post-h20] quarantined stale R4 $label at $destination" >&2
}
# 代码 SHA 漂移时 final gate 要求 Stage1 consolidation 与 R4 reference
# 同步重建。只移动 R4 派生产物，且在唯一 H20 锁、尚无 worker 时执行；
# R3 source 始终只读。
quarantine_stale_r4_derived_root "$STAGE1_ROOT" stage1
quarantine_stale_r4_derived_root "$R4_LABEL_ROOT" label_reference
if (( H20_REPAIR_REQUIRED == 1 )); then
  echo "[r4-post-h20] owner repair preflight complete"
fi

echo "[r4-post-h20] 1/3 consolidate the three complete Stage-1 paths"
"$PY" "$POST" consolidate-stage1 --round r4 \
  --years "$INTERNAL_YEARS" --formal-years "$FORMAL_YEARS" \
  --paths weekly,daily,intraday --seeds 990203,3407,1729,1447,42 \
  2>&1 | tee "$LOG/consolidate_stage1.log"

for path in weekly daily intraday; do
  [[ -s "$STAGE1_ROOT/$path/path_ensemble_score.parquet" ]] || {
    echo "[r4-post-h20] missing Stage-1 path ensemble: $path" >&2
    exit 5
  }
  for seed in 990203 3407 1729 1447 42; do
    [[ -s "$STAGE1_ROOT/$path/seed_${seed}_score.parquet" ]] || {
      echo "[r4-post-h20] missing Stage-1 seed score: $path/$seed" >&2
      exit 5
    }
  done
done
[[ -s "$STAGE1_ROOT/manifest.json" ]] || {
  echo "[r4-post-h20] missing Stage-1 consolidation manifest" >&2
  exit 5
}
# 仅排除原子写崩溃可能遗留的 ``*.tmp.<pid>``；其他额外正式文件仍 fail-closed。
STAGE1_FILE_COUNT=$(find "$STAGE1_ROOT" -type f ! -name '*.tmp.*' ! -path '*/*.tmp.*/*' | wc -l | tr -d ' ')
[[ "$STAGE1_FILE_COUNT" == 19 ]] || {
  echo "[r4-post-h20] Stage-1 consolidation exact-set is $STAGE1_FILE_COUNT != 19" >&2
  exit 5
}

snapshot_label_tree() {
  "$PY" - "$1" <<'PY'
import json
import pathlib
import stat
import sys

root = pathlib.Path(sys.argv[1])
if not root.is_dir():
    raise FileNotFoundError(root)
rows = []
for path in [root, *sorted(root.rglob("*"))]:
    info = path.lstat()
    rows.append({
        "path": "." if path == root else str(path.relative_to(root)),
        "mode": stat.S_IFMT(info.st_mode),
        "size": info.st_size,
        "mtime_ns": info.st_mtime_ns,
        "ctime_ns": info.st_ctime_ns,
        "inode": info.st_ino,
    })
print(json.dumps(rows, sort_keys=True, separators=(",", ":")))
PY
}

echo "[r4-post-h20] 2/3 attest and reference the R3 KNN240 labels read-only"
R3_LABEL_ROOT=$R3_ROUND/cache/postprocess_r3/labels/knn240_fwd10
snapshot_label_tree "$R3_LABEL_ROOT" > "$LOG/r3_label_tree.before.json"
CUDA_VISIBLE_DEVICES=0 "$PY" "$POST" build-label-cache --round r4 \
  --reuse-from-round r3 --device cuda:0 \
  2>&1 | tee "$LOG/build_label_reference.log"
snapshot_label_tree "$R3_LABEL_ROOT" > "$LOG/r3_label_tree.after.json"
cmp -s "$LOG/r3_label_tree.before.json" "$LOG/r3_label_tree.after.json" || {
  echo "[r4-post-h20] R3 label source changed during read-only inheritance" >&2
  exit 5
}
[[ -s "$R4_LABEL_ROOT/manifest.json" ]] || {
  echo "[r4-post-h20] R4 label reference manifest was not committed" >&2
  exit 5
}
R4_LABEL_FILE_COUNT=$(find "$R4_LABEL_ROOT" -type f ! -name '*.tmp.*' ! -path '*/*.tmp.*/*' | wc -l | tr -d ' ')
[[ "$R4_LABEL_FILE_COUNT" == 1 ]] || {
  echo "[r4-post-h20] R4 label reference must contain only one manifest" >&2
  exit 5
}

# worker|physical GPU|path|seed list.  The preflight below proves that the
# expanded rows are exactly PATHS x SEEDS, with no duplicate owner.
LONG_ASSIGNMENTS=(
  "gpu0_worker0|0|weekly|990203,1729,42"
  "gpu0_worker0|0|daily|1729"
  "gpu0_worker1|0|weekly|1447"
  "gpu0_worker1|0|intraday|3407,1447"
  "gpu0_worker1|0|daily|3407"
  "gpu1_worker0|1|intraday|990203,1729,42"
  "gpu1_worker0|1|weekly|3407"
  "gpu1_worker1|1|daily|990203,1447,42"
)
declare -A LONG_OWNERS=()
for assignment in "${LONG_ASSIGNMENTS[@]}"; do
  IFS='|' read -r worker gpu path seed_csv <<< "$assignment"
  case "$worker:$gpu" in
    gpu0_worker0:0|gpu0_worker1:0|gpu1_worker0:1|gpu1_worker1:1) ;;
    *) echo "[r4-post-h20] invalid worker/GPU owner: $assignment" >&2; exit 6 ;;
  esac
  IFS=',' read -ra owned_seeds <<< "$seed_csv"
  for seed in "${owned_seeds[@]}"; do
    key="$path:$seed"
    [[ -z "${LONG_OWNERS[$key]:-}" ]] || {
      echo "[r4-post-h20] duplicate LONG owner: $key" >&2
      exit 6
    }
    LONG_OWNERS[$key]=$worker
  done
done
for path in weekly daily intraday; do
  for seed in 990203 3407 1729 1447 42; do
    [[ -n "${LONG_OWNERS[$path:$seed]:-}" ]] || {
      echo "[r4-post-h20] missing LONG owner: $path/$seed" >&2
      exit 6
    }
  done
done
[[ "${#LONG_OWNERS[@]}" == 15 ]] || {
  echo "[r4-post-h20] LONG ownership is not exactly 15 chains" >&2
  exit 6
}

run_long_worker() {
  local requested_worker=$1 requested_gpu=$2 assignment worker gpu path seed_csv
  shift 2
  for assignment in "$@"; do
    IFS='|' read -r worker gpu path seed_csv <<< "$assignment"
    [[ "$worker" == "$requested_worker" ]] || continue
    [[ "$gpu" == "$requested_gpu" ]] || {
      echo "[r4-post-h20] worker GPU identity drift: $assignment" >&2
      return 6
    }
    AQH_R4_LAUNCH_ID=$LAUNCH_ID \
      AQH_R4_STAGE2_LONG_OWNER="$requested_worker|$path|$seed_csv" \
      CUDA_VISIBLE_DEVICES=$requested_gpu "$PY" "$POST" long-infer \
      --round r4 --path "$path" --model-years "$INTERNAL_YEARS" \
      --seeds "$seed_csv" --device cuda:0
  done
}
export -f run_long_worker
export LAUNCH_ID PY POST INTERNAL_YEARS

LAUNCHED_PID=""
LAUNCHED_PGID=""
launch_process_group() {
  local label=$1 logfile=$2 pid pgid start state attempt pending_signal=0
  shift 2
  # TERM/INT 在 spawn 与 ACTIVE_RECORDS 注册的小窗口内只记录，不立即
  # 退出。子进程创建独立 session 后先 STOP，父进程完成 PID/starttime/
  # PGID 登记后才 CONT，从而消除 spawn→register 竞态。
  trap 'pending_signal=130' INT
  trap 'pending_signal=143' TERM
  setsid bash -c 'kill -STOP "$$"; exec "$@"' "aqh-r4-$label" "$@" \
    > "$logfile" 2>&1 &
  pid=$!
  state=""
  for attempt in {1..100}; do
    state=$(ps -o stat= -p "$pid" 2>/dev/null | tr -d '[:space:]')
    [[ "$state" == T* ]] && break
    kill -0 "$pid" 2>/dev/null || break
    sleep 0.01
  done
  if [[ "$state" != T* ]]; then
    kill -KILL "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true
    trap 'exit 130' INT
    trap 'exit 143' TERM
    echo "[r4-post-h20] failed to stop/register worker group $label" >&2
    return 6
  fi
  start=$(pid_start_identity "$pid")
  pgid=$(ps -o pgid= -p "$pid" | tr -d '[:space:]')
  if [[ "$pgid" != "$pid" ]]; then
    kill -KILL -- "-$pgid" 2>/dev/null || kill -KILL "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true
    trap 'exit 130' INT
    trap 'exit 143' TERM
    echo "[r4-post-h20] worker $label did not receive a unique process group" >&2
    return 6
  fi
  ACTIVE_RECORDS+=("$pid|$pgid|$start|$label")
  atomic_scalar "$pid" "$LOG/${label}.pid"
  atomic_scalar 255 "$LOG/${label}.exitcode"
  kill -CONT -- "-$pgid"
  LAUNCHED_PID=$pid
  LAUNCHED_PGID=$pgid
  trap 'exit 130' INT
  trap 'exit 143' TERM
  (( pending_signal == 0 )) || exit "$pending_signal"
}

echo "[r4-post-h20] 3/3 run four mutually exclusive LONG inference workers"
WORKER_PIDS=()
WORKER_PGIDS=()
WORKER_NAMES=()
for worker_gpu in \
  gpu0_worker0:0 gpu0_worker1:0 gpu1_worker0:1 gpu1_worker1:1; do
  worker=${worker_gpu%%:*}
  gpu=${worker_gpu##*:}
  launch_process_group "$worker" "$LOG/${worker}.log" \
    bash -euo pipefail -c 'run_long_worker "$@"' "aqh-r4-$worker" \
    "$worker" "$gpu" "${LONG_ASSIGNMENTS[@]}"
  WORKER_PIDS+=("$LAUNCHED_PID")
  WORKER_PGIDS+=("$LAUNCHED_PGID")
  WORKER_NAMES+=("$worker")
done

WORKER_FAILURES=()
for index in "${!WORKER_PIDS[@]}"; do
  pid=${WORKER_PIDS[$index]}
  pgid=${WORKER_PGIDS[$index]}
  worker=${WORKER_NAMES[$index]}
  set +e
  wait "$pid"
  rc=$?
  set -e
  if pgid_has_live_members "$pgid"; then
    echo "[r4-post-h20] worker $worker returned while descendants still occupy PGID $pgid" >&2
    (( rc == 0 )) && rc=74
  else
    pgid_rc=$?
    if (( pgid_rc == 1 )); then
      remove_active_pid "$pid"
    else
      echo "[r4-post-h20] worker $worker PGID inspection failed; retaining ownership" >&2
      (( rc == 0 )) && rc=74
    fi
  fi
  atomic_scalar "$rc" "$LOG/${worker}.exitcode"
  (( rc == 0 )) || WORKER_FAILURES+=("$worker=$rc")
done
if (( ${#WORKER_FAILURES[@]} > 0 )); then
  echo "[r4-post-h20] LONG worker failures: ${WORKER_FAILURES[*]}" >&2
  exit 7
fi

# Worker exit=0 只能说明四条 owner 链均已返回；由 master 再独立对
# 1800 个正式 chunk 做 exact-set、逐文件 SHA、shape/dtype 与 weak finite
# 门禁，全部通过后才允许提交 H20 exit=0。
"$PY" "$POST" verify-long-completion --round r4 \
  --paths weekly,daily,intraday --model-years "$INTERNAL_YEARS" \
  --seeds 990203,3407,1729,1447,42 \
  2>&1 | tee "$LOG/verify_long_completion.log"

LONG_ROOT=$ROUND/cache/postprocess_r4/long
EXPECTED_LONG_COUNT=0
TARGET_LONG_COUNT=0
for path in weekly daily intraday; do
  for model_year in {2017..2026}; do
    for seed in 990203 3407 1729 1447 42; do
      for calendar_year in $(seq $((model_year - 11)) "$model_year"); do
        manifest=$LONG_ROOT/$path/model_year=$model_year/seed=$seed/calendar_year=$calendar_year/manifest.json
        [[ -s "$manifest" ]] || {
          echo "[r4-post-h20] missing LONG manifest: $manifest" >&2
          exit 8
        }
        EXPECTED_LONG_COUNT=$((EXPECTED_LONG_COUNT + 1))
        if [[ "$calendar_year" == "$model_year" ]]; then
          TARGET_LONG_COUNT=$((TARGET_LONG_COUNT + 1))
        fi
      done
    done
  done
done
ACTUAL_LONG_COUNT=$(find "$LONG_ROOT" -type f -name manifest.json ! -path '*/*.tmp.*/*' | wc -l | tr -d ' ')
[[ "$EXPECTED_LONG_COUNT" == 1800 && "$ACTUAL_LONG_COUNT" == 1800 ]] || {
  echo "[r4-post-h20] LONG manifest count expected/actual=$EXPECTED_LONG_COUNT/$ACTUAL_LONG_COUNT != 1800" >&2
  exit 8
}
[[ "$TARGET_LONG_COUNT" == 150 ]] || {
  echo "[r4-post-h20] LONG target manifest count $TARGET_LONG_COUNT != 150" >&2
  exit 8
}

echo "[r4-post-h20] PASS: Stage-1 exact gate, read-only labels, LONG 1800/1800 target 150/150"
