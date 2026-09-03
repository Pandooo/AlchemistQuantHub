#!/usr/bin/env bash
# R4 dedicated Stage-2 ECS plane: Huayuan LONG then SHORT only.
# No server tree, RQAlpha backtest, or cross-round writes are permitted here.
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "$(cd "$SCRIPT_DIR/../../../../../.." && pwd)"

: "${AQH_R4_LAUNCH_ID:?set the completed R4 Daily/Intraday launch id}"
LAUNCH_ID=$AQH_R4_LAUNCH_ID
[[ "$LAUNCH_ID" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{7,79}$ ]] || {
  echo "[r4-post-ecs] invalid AQH_R4_LAUNCH_ID" >&2
  exit 2
}

if [[ -n "${ECS_PY_BIN:-}" ]]; then
  PY=$ECS_PY_BIN
elif [[ -x /root/.venvs/aqh-cpu/bin/python ]]; then
  PY=/root/.venvs/aqh-cpu/bin/python
elif [[ -x .venv-ecs/bin/python3 ]]; then
  PY=.venv-ecs/bin/python3
elif [[ -x .venv_ecs/bin/python3 ]]; then
  PY=.venv_ecs/bin/python3
elif [[ -x .venv/bin/python3 ]]; then
  PY=.venv/bin/python3
else
  PY=$(command -v python3 || true)
fi
[[ -n "$PY" && -x "$PY" ]] || {
  echo "[r4-post-ecs] Python runtime is not executable: $PY" >&2
  exit 2
}

ROUND=factor/panyue/abcm_research/rounds/r4
POST=factor/panyue/abcm_research/exploration/postprocess_r3.py
COORD=$ROUND/deployment/r4_four_gpu_schedule.py
FINAL_GATE=$ROUND/deployment/r4_stage2_gate.py
LOG=$ROUND/logs/postprocess_ecs_${LAUNCH_ID}
FINAL_GATE_OUTPUT=$ROUND/results/stage2_gate.json
BENCHMARK_ROOT=$ROUND/results/gpu_benchmark/$LAUNCH_ID
DAILY_PLAN=$BENCHMARK_ROOT/daily/plan.json
INTRADAY_PLAN=$BENCHMARK_ROOT/intraday/plan.json
INTERNAL_YEARS=2017-2026
FORMAL_YEARS=2018-2026
TARGET_YEARS=(2018 2019 2020 2021 2022 2023 2024 2025 2026)

export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
unset AQH_FACTOR_ROUND_DIR

atomic_scalar() {
  local value=$1 target=$2 tmp
  tmp="${target}.tmp.$$"
  printf '%s\n' "$value" > "$tmp"
  mv "$tmp" "$target"
}

LAUNCH_FILE=$ROUND/run_r4_postprocess_ecs.launch_id
ECS_EXITCODE=$ROUND/run_r4_postprocess_ecs.exitcode
SHARED_ROOT=${AQH_R4_STAGE2_LOCK_PROBE_ROOT:-$ROUND}
SHARED_LOCK=$SHARED_ROOT/.r4_stage2_phase.lock
SHARED_OWNER=$SHARED_LOCK/owner.json
SHARED_PHASE=ecs
SHARED_HELD=0
SHARED_TOKEN=""
MASTER_STATE_STARTED=0
IDEMPOTENT_CANDIDATE=0
IDEMPOTENT_CONFIRMED=0
ACTIVE_RECORDS=()
WORK_ROOT=""
SHM_LAUNCH_ROOT=""
SHM_OWNER=""
SHM_TOKEN=""
SHM_HELD=0
ATTESTATION_KEY=""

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
import os
import pathlib
import subprocess
import sys

pid = int(sys.argv[1])
stat_path = pathlib.Path(f"/proc/{pid}/stat")
if stat_path.is_file():
    text = stat_path.read_text(encoding="utf-8")
    end = text.rfind(")")
    fields = text[end + 2 :].split()
    if end < 0 or len(fields) <= 19:
        raise RuntimeError("malformed proc stat")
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
import pathlib
import subprocess
import sys

path = pathlib.Path(sys.argv[1])
try:
    payload = json.loads(path.read_text(encoding="utf-8"))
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
if payload["hostname"] != sys.argv[2]:
    print("cross-host shared owner; refusing stale inference", file=sys.stderr)
    raise SystemExit(41)
if payload["boot_id"] != sys.argv[3]:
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
    "token": sys.argv[2], "launch_id": sys.argv[3], "phase": sys.argv[4],
    "hostname": sys.argv[5], "boot_id": sys.argv[6], "pid": int(sys.argv[7]),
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
        (( rollback_rc == 0 )) || echo "[r4-post-ecs] failed to rollback owned incomplete shared claim; fail closed" >&2
        return 3
      fi
      return 0
    fi
    set +e
    stale_token=$(inspect_shared_owner)
    inspect_rc=$?
    set -e
    if (( inspect_rc != 20 )); then
      echo "[r4-post-ecs] shared Stage-2 lock is live or ambiguous (rc=$inspect_rc)" >&2
      return 3
    fi
    quarantine=${SHARED_LOCK}.stale.$(date +%s).${stale_token:0:16}.$RANDOM
    if mv "$SHARED_LOCK" "$quarantine" 2>/dev/null; then
      echo "[r4-post-ecs] quarantined strongly-proven same-host stale lock: $quarantine" >&2
    fi
  done
  echo "[r4-post-ecs] failed to atomically claim shared Stage-2 lock" >&2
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
  "$PY" - "$FINAL_GATE_OUTPUT" "$LAUNCH_ID" "$ROUND/run_r4_postprocess_h20.exitcode" \
    "$phase" "$failure_rc" <<'PY'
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
        "wrapper": "ecs",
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
    echo "[r4-post-ecs] injected PGID inspection failure" >&2
    return 2
  fi
  if ! listing=$(ps -eo pgid=,stat=); then
    echo "[r4-post-ecs] failed to inspect process groups" >&2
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
        echo "[r4-post-ecs] $label PID/PGID identity changed; refusing recycled-PID signal" >&2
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
      echo "[r4-post-ecs] cannot prove PGID $pgid empty; refusing cleanup" >&2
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
          echo "[r4-post-ecs] cannot prove PGID $pgid state after TERM" >&2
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
      echo "[r4-post-ecs] cannot prove PGID $pgid empty before KILL" >&2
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
          echo "[r4-post-ecs] cannot prove PGID $pgid state after KILL" >&2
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
  echo "[r4-post-ecs] child termination exceeded bounded TERM/KILL window" >&2
  return 1
}
release_local_scratch() {
  return 0
}
on_exit() {
  local rc=$? stop_rc scratch_rc=0 release_rc=0 write_rc=0 invalidate_rc=0
  trap - EXIT INT TERM
  set +e
  bounded_terminate_children
  stop_rc=$?
  (( rc == 0 && stop_rc != 0 )) && rc=71
  if (( stop_rc == 0 )); then
    release_local_scratch
    scratch_rc=$?
    (( rc == 0 && scratch_rc != 0 )) && rc=75
  fi
  unset AQH_R4_STAGE2_ATTESTATION_KEY ATTESTATION_KEY
  if (( MASTER_STATE_STARTED == 1 )); then
    (( rc == 255 )) && rc=70
    atomic_scalar "$rc" "$ECS_EXITCODE"
    write_rc=$?
    (( rc == 0 && write_rc != 0 )) && rc=72
  elif (( IDEMPOTENT_CANDIDATE == 1 && IDEMPOTENT_CONFIRMED == 0 && rc != 0 )); then
    atomic_scalar "$rc" "$ECS_EXITCODE"
    write_rc=$?
  fi
  if (( rc != 0 && (MASTER_STATE_STARTED == 1 || IDEMPOTENT_CANDIDATE == 1) )); then
    write_failed_gate_report ecs-current-code-validation "$rc"
    invalidate_rc=$?
    if (( write_rc != 0 || invalidate_rc != 0 )); then
      echo "[r4-post-ecs] failed to persist stale-success invalidation; retaining shared lock" >&2
      stop_rc=1
      (( rc == 0 )) && rc=76
    fi
  fi
  if (( stop_rc == 0 && scratch_rc == 0 )); then
    release_shared_phase_lock
    release_rc=$?
    if (( release_rc != 0 )); then
      (( rc == 0 )) && rc=73
      if (( MASTER_STATE_STARTED == 1 )); then
        atomic_scalar "$rc" "$ECS_EXITCODE" || true
        write_failed_gate_report ecs-lock-release "$rc" || true
      fi
    fi
  else
    echo "[r4-post-ecs] retaining shared lock because workers/scratch could not be proven clean" >&2
  fi
  exit "$rc"
}
trap on_exit EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if [[ "${AQH_R4_STAGE2_LOCK_PROBE:-0}" == 1 ]]; then
  acquire_shared_phase_lock
  echo "[r4-post-ecs] lock probe acquired $SHARED_LOCK"
  if [[ "${AQH_R4_STAGE2_LOCK_PROBE_FAIL_PGID_INSPECTION:-0}" == 1 ]]; then
    ACTIVE_RECORDS+=("999999999|999999999|probe|injected-pgid-inspection")
    exit 0
  fi
  if [[ "${AQH_R4_STAGE2_LOCK_PROBE_FAIL_STALE_SUCCESS:-0}" == 1 ]]; then
    ECS_EXITCODE=$SHARED_ROOT/run_r4_postprocess_ecs.exitcode
    FINAL_GATE_OUTPUT=$SHARED_ROOT/stage2_gate.json
    atomic_scalar 0 "$ECS_EXITCODE"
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
  echo "[r4-post-ecs] missing flock" >&2
  exit 2
}
command -v setsid >/dev/null || {
  echo "[r4-post-ecs] missing setsid" >&2
  exit 2
}
exec 9>"$ROUND/run_r4_postprocess_ecs.lock"
flock -n 9 || {
  echo "[r4-post-ecs] another R4 ECS Stage-2 master holds the local lock" >&2
  exit 3
}
acquire_shared_phase_lock

if [[ -s "$LAUNCH_FILE" && "$(<"$LAUNCH_FILE")" != "$LAUNCH_ID" ]]; then
  echo "[r4-post-ecs] launch identity drift in $LAUNCH_FILE" >&2
  exit 3
fi
if [[ -s "$LAUNCH_FILE" && "$(<"$LAUNCH_FILE")" == "$LAUNCH_ID" \
      && "$(cat "$ECS_EXITCODE" 2>/dev/null || true)" == 0 ]]; then
  IDEMPOTENT_CANDIDATE=1
else
  MASTER_STATE_STARTED=1
  atomic_scalar "$LAUNCH_ID" "$LAUNCH_FILE"
  atomic_scalar "$$" "$ROUND/run_r4_postprocess_ecs.pid"
  atomic_scalar 255 "$ECS_EXITCODE"
fi
mkdir -p "$LOG"

H20_LAUNCH_FILE=$ROUND/run_r4_postprocess_h20.launch_id
H20_EXITCODE=$ROUND/run_r4_postprocess_h20.exitcode
[[ -s "$H20_LAUNCH_FILE" && "$(<"$H20_LAUNCH_FILE")" == "$LAUNCH_ID" ]] || {
  echo "[r4-post-ecs] H20 Stage-2 launch identity is missing or different" >&2
  exit 4
}
[[ "$(cat "$H20_EXITCODE" 2>/dev/null || true)" == 0 ]] || {
  echo "[r4-post-ecs] H20 Stage-2 did not finish with exit=0" >&2
  exit 4
}
[[ -s "$FINAL_GATE" ]] || {
  echo "[r4-post-ecs] missing authoritative final gate: $FINAL_GATE" >&2
  exit 4
}
if (( IDEMPOTENT_CANDIDATE == 0 )); then
  "$PY" "$FINAL_GATE" begin --round-dir "$ROUND" \
    --output "$FINAL_GATE_OUTPUT" --launch-id "$LAUNCH_ID" \
    --h20-exitcode "$H20_EXITCODE"
fi

for plan in "$DAILY_PLAN" "$INTRADAY_PLAN"; do
  [[ -s "$plan" ]] || {
    echo "[r4-post-ecs] missing launch-bound Stage-1 plan: $plan" >&2
    exit 4
  }
done
EXISTING_STAGE1_GATE=$ROUND/results/stage1_gate.json
[[ -s "$EXISTING_STAGE1_GATE" ]] || {
  echo "[r4-post-ecs] missing completed Stage-1 gate" >&2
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
"$PY" "$COORD" stage1-gate --round-dir "$ROUND" \
  --launch-id "$LAUNCH_ID" --daily-plan "$DAILY_PLAN" \
  --intraday-plan "$INTRADAY_PLAN" \
  --output "$LOG/stage1_gate_recheck.json" \
  > "$LOG/stage1_gate_recheck.stdout.json"

verify_final_gate() {
  "$PY" "$FINAL_GATE" verify --round-dir "$ROUND" \
    --launch-id "$LAUNCH_ID" --h20-exitcode "$H20_EXITCODE" "$@"
}

EXPECTED_PROJECT_DATA_ROOT=${AQH_EXPECTED_PROJECT_DATA_ROOT:-/lakebase/panyue/aqh-data}
EXPECTED_RAW_ROOT=${AQH_EXPECTED_RAW_ROOT:-/lakebase/data/raw}
[[ -L .data ]] || {
  echo "[r4-post-ecs] .data must be a Lakebase symlink" >&2
  exit 4
}
ACTUAL_PROJECT_DATA_ROOT=$(readlink -f .data)
EXPECTED_PROJECT_DATA_ROOT=$(readlink -f "$EXPECTED_PROJECT_DATA_ROOT")
ACTUAL_RAW_ROOT=$(readlink -f .data/raw)
EXPECTED_RAW_ROOT=$(readlink -f "$EXPECTED_RAW_ROOT")
[[ "$ACTUAL_PROJECT_DATA_ROOT" == "$EXPECTED_PROJECT_DATA_ROOT" ]] || {
  echo "[r4-post-ecs] .data identity mismatch" >&2
  exit 4
}
[[ -L .data/raw && "$ACTUAL_RAW_ROOT" == "$EXPECTED_RAW_ROOT" ]] || {
  echo "[r4-post-ecs] public raw identity mismatch" >&2
  exit 4
}

# 先由当前 postprocess 代码验证每个 LONG chunk 的 manifest/SHA/shape/dtype，
# 再做 shell exact count。两者都在共享阶段锁内，H20 不可同时 repair。
PYTHONDONTWRITEBYTECODE=1 "$PY" "$POST" verify-long-completion --round r4 \
  --paths weekly,daily,intraday --model-years "$INTERNAL_YEARS" \
  --seeds 990203,3407,1729,1447,42 \
  > "$LOG/verify_long_completion.log" 2>&1

LONG_ROOT=$ROUND/cache/postprocess_r4/long
EXPECTED_LONG_COUNT=0
TARGET_LONG_COUNT=0
for path in weekly daily intraday; do
  for model_year in {2017..2026}; do
    for seed in 990203 3407 1729 1447 42; do
      for calendar_year in $(seq $((model_year - 11)) "$model_year"); do
        manifest=$LONG_ROOT/$path/model_year=$model_year/seed=$seed/calendar_year=$calendar_year/manifest.json
        [[ -s "$manifest" ]] || {
          echo "[r4-post-ecs] missing GPU LONG manifest: $manifest" >&2
          exit 4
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
  echo "[r4-post-ecs] GPU LONG manifest count expected/actual=$EXPECTED_LONG_COUNT/$ACTUAL_LONG_COUNT != 1800" >&2
  exit 4
}
[[ "$TARGET_LONG_COUNT" == 150 ]] || {
  echo "[r4-post-ecs] GPU LONG target manifest count $TARGET_LONG_COUNT != 150" >&2
  exit 4
}

# 同 launch 已 PASS 时不把 0 改回 255，也不重跑树。必须先用当前
# final-gate 代码只读重验 Stage-1/consolidation/label/LONG/双树全部契约。
if [[ -s "$LAUNCH_FILE" && "$(<"$LAUNCH_FILE")" == "$LAUNCH_ID" \
      && "$(cat "$ECS_EXITCODE" 2>/dev/null || true)" == 0 ]]; then
  verify_final_gate > "$LOG/idempotent_final_gate.log" 2>&1
  IDEMPOTENT_CONFIRMED=1
  echo "[r4-post-ecs] PASS: launch $LAUNCH_ID already completed and current-code final gate passed"
  exit 0
fi

CPU_COUNT=$(getconf _NPROCESSORS_ONLN)
MEM_KB=$(awk '/MemTotal:/ {print $2}' /proc/meminfo)
YEAR_WORKERS=${AQH_R4_STAGE2_YEAR_WORKERS:-9}
[[ "$YEAR_WORKERS" =~ ^[0-9]+$ ]] || {
  echo "[r4-post-ecs] AQH_R4_STAGE2_YEAR_WORKERS must be an integer" >&2
  exit 5
}
(( YEAR_WORKERS >= 1 && YEAR_WORKERS <= ${#TARGET_YEARS[@]} )) || {
  echo "[r4-post-ecs] AQH_R4_STAGE2_YEAR_WORKERS must be in [1, 9]" >&2
  exit 5
}
TREE_THREADS=${AQH_R4_STAGE2_TREE_THREADS:-6}
[[ "$TREE_THREADS" =~ ^[0-9]+$ ]] || {
  echo "[r4-post-ecs] AQH_R4_STAGE2_TREE_THREADS must be an integer" >&2
  exit 5
}
(( TREE_THREADS >= 1 )) || {
  echo "[r4-post-ecs] AQH_R4_STAGE2_TREE_THREADS must be positive" >&2
  exit 5
}
(( YEAR_WORKERS * TREE_THREADS <= CPU_COUNT )) || {
  echo "[r4-post-ecs] requested tree threads oversubscribe $CPU_COUNT CPUs" >&2
  exit 5
}
echo "[r4-post-ecs] python=$PY cpu=$CPU_COUNT mem_kb=$MEM_KB year_workers=$YEAR_WORKERS tree_threads_each=$TREE_THREADS"
"$PY" -c 'import lightgbm, numpy, pandas, pyarrow; print("runtime", lightgbm.__version__, numpy.__version__, pandas.__version__, pyarrow.__version__)'

# x/y memmap 仅允许落 node-local tmpfs。稳定 launch root 内的 owner 同时绑定
# token/hostname/boot_id/PID starttime；只有持有本机 flock 且四重身份证明旧
# owner 已失效时才清理。无 owner 的历史 PID-suffix 目录不做推断，直接 fail closed。
[[ -d /dev/shm && -w /dev/shm ]] || {
  echo "[r4-post-ecs] /dev/shm is unavailable or not writable; refusing Lakebase scratch fallback" >&2
  exit 5
}
shopt -s nullglob
LEGACY_SHM_ROOTS=(/dev/shm/aqh-r4-stage2-${LAUNCH_ID}-*)
shopt -u nullglob
if (( ${#LEGACY_SHM_ROOTS[@]} > 0 )); then
  echo "[r4-post-ecs] ambiguous legacy scratch roots lack strong owner proof: ${LEGACY_SHM_ROOTS[*]}" >&2
  exit 5
fi

SHM_LAUNCH_ROOT=/dev/shm/aqh-r4-stage2-${LAUNCH_ID}
SHM_OWNER=$SHM_LAUNCH_ROOT/owner.json
WORK_ROOT=$SHM_LAUNCH_ROOT/work

inspect_scratch_owner() {
  "$PY" - "$SHM_OWNER" "$CURRENT_HOST" "$CURRENT_BOOT_ID" "$LAUNCH_ID" <<'PY'
import hashlib
import json
import pathlib
import subprocess
import sys

path = pathlib.Path(sys.argv[1])
try:
    payload = json.loads(path.read_text(encoding="utf-8"))
except Exception as exc:
    print(f"ambiguous scratch owner: {exc}", file=sys.stderr)
    raise SystemExit(43)
required = {
    "schema", "token", "launch_id", "hostname", "boot_id", "pid",
    "pid_start", "started_at",
}
if (
    not isinstance(payload, dict)
    or not required.issubset(payload)
    or payload.get("schema") != "aqh.abcm.r4.stage2_scratch_owner.v1"
    or not isinstance(payload.get("token"), str)
    or len(payload["token"]) < 16
    or not isinstance(payload.get("pid"), int)
    or payload["pid"] <= 1
    or not isinstance(payload.get("pid_start"), str)
):
    print("ambiguous scratch owner schema", file=sys.stderr)
    raise SystemExit(43)
if payload["hostname"] != sys.argv[2]:
    print("scratch owner hostname differs; refusing cleanup", file=sys.stderr)
    raise SystemExit(41)
if payload["boot_id"] != sys.argv[3]:
    print("scratch owner boot identity differs; refusing cleanup", file=sys.stderr)
    raise SystemExit(42)
if payload["launch_id"] != sys.argv[4]:
    print("scratch owner launch identity differs; refusing cleanup", file=sys.stderr)
    raise SystemExit(45)

def process_start(pid: int) -> str | None:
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
print("scratch owner is still live", file=sys.stderr)
raise SystemExit(40)
PY
}

write_scratch_owner() {
  "$PY" - "$SHM_OWNER" "$SHM_TOKEN" "$LAUNCH_ID" "$CURRENT_HOST" \
    "$CURRENT_BOOT_ID" "$$" "$CURRENT_PID_START" <<'PY'
import datetime
import json
import os
import pathlib
import sys

path = pathlib.Path(sys.argv[1])
payload = {
    "schema": "aqh.abcm.r4.stage2_scratch_owner.v1",
    "token": sys.argv[2], "launch_id": sys.argv[3], "hostname": sys.argv[4],
    "boot_id": sys.argv[5], "pid": int(sys.argv[6]), "pid_start": sys.argv[7],
    "started_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
}
temp = path.with_name(f".owner.json.tmp.{sys.argv[6]}")
temp.write_bytes(json.dumps(payload, sort_keys=True, indent=2).encode("utf-8"))
os.replace(temp, path)
PY
}

rollback_new_scratch_claim() {
  local rc
  "$PY" - "$SHM_LAUNCH_ROOT" "$SHM_TOKEN" "$$" <<'PY'
import json
import pathlib
import sys

root = pathlib.Path(sys.argv[1])
token = sys.argv[2]
pid = sys.argv[3]
for path in list(root.iterdir()):
    if path.name == "owner.json":
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("token") != token or payload.get("pid") != int(pid):
            raise RuntimeError("new scratch owner changed; refusing rollback")
    elif path.name != f".owner.json.tmp.{pid}":
        raise RuntimeError("new scratch claim contains foreign entry")
for path in list(root.iterdir()):
    path.unlink()
root.rmdir()
PY
  rc=$?
  (( rc != 0 )) || SHM_HELD=0
  return "$rc"
}

claim_local_scratch() {
  local attempt inspect_rc stale_token quarantine write_rc rollback_rc
  SHM_TOKEN=$("$PY" -c 'import secrets; print(secrets.token_hex(24))')
  for attempt in 1 2 3; do
    if mkdir -m 700 "$SHM_LAUNCH_ROOT" 2>/dev/null; then
      SHM_HELD=1
      set +e
      write_scratch_owner
      write_rc=$?
      set -e
      if (( write_rc != 0 )); then
        set +e
        rollback_new_scratch_claim
        rollback_rc=$?
        set -e
        (( rollback_rc == 0 )) || echo "[r4-post-ecs] failed to rollback owned incomplete scratch claim; fail closed" >&2
        return 5
      fi
      mkdir -m 700 "$WORK_ROOT"
      return 0
    fi
    set +e
    stale_token=$(inspect_scratch_owner)
    inspect_rc=$?
    set -e
    if (( inspect_rc != 20 )); then
      echo "[r4-post-ecs] scratch root is live or ambiguous (rc=$inspect_rc)" >&2
      return 5
    fi
    quarantine=${SHM_LAUNCH_ROOT}.stale.$(date +%s).${stale_token:0:16}.$RANDOM
    if mv "$SHM_LAUNCH_ROOT" "$quarantine" 2>/dev/null; then
      "$PY" - "$quarantine" "$stale_token" "$LAUNCH_ID" <<'PY'
import json
import pathlib
import shutil
import sys

root = pathlib.Path(sys.argv[1])
owner = json.loads((root / "owner.json").read_text(encoding="utf-8"))
if (
    owner.get("token") != sys.argv[2]
    or owner.get("launch_id") != sys.argv[3]
    or not root.name.startswith("aqh-r4-stage2-")
):
    raise RuntimeError("quarantined scratch identity changed; refusing cleanup")
shutil.rmtree(root)
PY
      echo "[r4-post-ecs] removed strongly-proven same-host stale scratch $quarantine" >&2
    fi
  done
  echo "[r4-post-ecs] failed to atomically claim node-local scratch" >&2
  return 5
}

release_local_scratch() {
  local rc
  (( SHM_HELD == 1 )) || return 0
  "$PY" - "$SHM_LAUNCH_ROOT" "$SHM_TOKEN" "$LAUNCH_ID" "$CURRENT_HOST" \
    "$CURRENT_BOOT_ID" "$$" "$CURRENT_PID_START" <<'PY'
import json
import pathlib
import shutil
import sys

root = pathlib.Path(sys.argv[1])
owner_path = root / "owner.json"
payload = json.loads(owner_path.read_text(encoding="utf-8"))
expected = {
    "token": sys.argv[2], "launch_id": sys.argv[3], "hostname": sys.argv[4],
    "boot_id": sys.argv[5], "pid": int(sys.argv[6]), "pid_start": sys.argv[7],
}
if any(payload.get(key) != value for key, value in expected.items()):
    raise RuntimeError("scratch ownership changed; refusing cleanup")
if root.parent != pathlib.Path("/dev/shm") or not root.name.startswith("aqh-r4-stage2-"):
    raise RuntimeError("scratch path escaped /dev/shm namespace")
shutil.rmtree(root)
PY
  rc=$?
  (( rc != 0 )) || SHM_HELD=0
  return "$rc"
}

claim_local_scratch
[[ "$(stat -f -c %T "$WORK_ROOT")" == tmpfs ]] || {
  echo "[r4-post-ecs] $WORK_ROOT is not backed by tmpfs" >&2
  exit 5
}

ATTESTATION=$WORK_ROOT/input_attestation.json
ATTESTATION_KEY=$("$PY" -c 'import secrets; print(secrets.token_hex(32))')
AQH_R4_STAGE2_ATTESTATION_KEY=$ATTESTATION_KEY \
  "$PY" "$POST" prepare-stage2-inputs --round r4 \
    --launch-id "$LAUNCH_ID" --master-pid "$$" \
    --work-root "$WORK_ROOT" --output "$ATTESTATION" \
    --target-years "$FORMAL_YEARS" --year-workers "$YEAR_WORKERS" \
    2>&1 | tee "$LOG/input_attestation.log"
[[ -f "$ATTESTATION" && "$(stat -c %a "$ATTESTATION")" == 400 ]] || {
  echo "[r4-post-ecs] signed input attestation is missing or not read-only" >&2
  exit 5
}
REQUIRED_SHM_BYTES=$("$PY" -c \
  'import json,sys; print(json.load(open(sys.argv[1]))["scratch"]["required_bytes_with_25pct_margin_and_1g_reserve"])' \
  "$ATTESTATION")
SHM_AVAILABLE_BYTES=$(df -PB1 "$WORK_ROOT" | awk 'NR==2 {print $4}')
[[ "$REQUIRED_SHM_BYTES" =~ ^[0-9]+$ && "$SHM_AVAILABLE_BYTES" =~ ^[0-9]+$ ]] || {
  echo "[r4-post-ecs] failed to determine /dev/shm capacity" >&2
  exit 5
}
(( SHM_AVAILABLE_BYTES >= REQUIRED_SHM_BYTES )) || {
  echo "[r4-post-ecs] insufficient /dev/shm: available=$SHM_AVAILABLE_BYTES required=$REQUIRED_SHM_BYTES; refusing Lakebase fallback" >&2
  exit 5
}
echo "[r4-post-ecs] node-local scratch capacity PASS available=$SHM_AVAILABLE_BYTES required=$REQUIRED_SHM_BYTES"
export AQH_R4_STAGE2_INPUT_ATTESTATION=$ATTESTATION
export AQH_R4_STAGE2_ATTESTATION_KEY=$ATTESTATION_KEY
export AQH_R4_STAGE2_LAUNCH_ID=$LAUNCH_ID
export AQH_R4_STAGE2_MASTER_PID=$$
export AQH_R4_STAGE2_WORK_ROOT=$WORK_ROOT

LAUNCHED_PID=""
LAUNCHED_PGID=""
launch_process_group() {
  local label=$1 logfile=$2 pid pgid start state attempt pending_signal=0
  shift 2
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
    echo "[r4-post-ecs] failed to stop/register worker group $label" >&2
    return 6
  fi
  start=$(pid_start_identity "$pid")
  pgid=$(ps -o pgid= -p "$pid" | tr -d '[:space:]')
  if [[ "$pgid" != "$pid" ]]; then
    kill -KILL -- "-$pgid" 2>/dev/null || kill -KILL "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true
    trap 'exit 130' INT
    trap 'exit 143' TERM
    echo "[r4-post-ecs] worker $label did not receive a unique process group" >&2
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

run_year_phase() {
  local phase=$1 command=$2 offset index year pid pgid rc label pgid_rc
  local -a batch_pids batch_pgids batch_years failures
  failures=()
  for ((offset=0; offset<${#TARGET_YEARS[@]}; offset+=YEAR_WORKERS)); do
    batch_pids=()
    batch_pgids=()
    batch_years=()
    for ((index=offset; index<offset+YEAR_WORKERS && index<${#TARGET_YEARS[@]}; index++)); do
      year=${TARGET_YEARS[$index]}
      label=${phase}_${year}
      launch_process_group "$label" "$LOG/${label}.log" env \
        OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 \
        ARROW_NUM_THREADS=1 ARROW_IO_THREADS=1 \
        "$PY" "$POST" "$command" --round r4 --target-years "$year" \
        --n-jobs "$TREE_THREADS"
      batch_pids+=("$LAUNCHED_PID")
      batch_pgids+=("$LAUNCHED_PGID")
      batch_years+=("$year")
    done
    for index in "${!batch_pids[@]}"; do
      pid=${batch_pids[$index]}
      pgid=${batch_pgids[$index]}
      year=${batch_years[$index]}
      set +e
      wait "$pid"
      rc=$?
      set -e
      if pgid_has_live_members "$pgid"; then
        echo "[r4-post-ecs] $phase/$year returned while descendants still occupy PGID $pgid" >&2
        (( rc == 0 )) && rc=74
      else
        pgid_rc=$?
        if (( pgid_rc == 1 )); then
          remove_active_pid "$pid"
        else
          echo "[r4-post-ecs] $phase/$year PGID inspection failed; retaining ownership" >&2
          (( rc == 0 )) && rc=74
        fi
      fi
      atomic_scalar "$rc" "$LOG/${phase}_${year}.exitcode"
      (( rc == 0 )) || failures+=("$year=$rc")
    done
    if (( ${#failures[@]} > 0 )); then
      echo "[r4-post-ecs] $phase worker failures: ${failures[*]}" >&2
      return 6
    fi
  done
}

echo "[r4-post-ecs] 1/4 fit nine target-year Huayuan LONG shards"
run_year_phase fit_long fit-huayuan

echo "[r4-post-ecs] 2/4 aggregate LONG five-seed trees"
"$PY" "$POST" aggregate-huayuan --round r4 \
  --target-years "$FORMAL_YEARS" 2>&1 | tee "$LOG/aggregate_long.log"

echo "[r4-post-ecs] 3/4 fit nine target-year Huayuan SHORT shards"
run_year_phase fit_short fit-huayuan-short

echo "[r4-post-ecs] 4/4 aggregate SHORT and run the single authoritative gate"
"$PY" "$POST" aggregate-huayuan-short --round r4 \
  --target-years "$FORMAL_YEARS" 2>&1 | tee "$LOG/aggregate_short.log"

verify_final_gate --output "$FINAL_GATE_OUTPUT" \
  2>&1 | tee "$LOG/final_gate.log"

echo "[r4-post-ecs] PASS: R4 Huayuan LONG and SHORT exact-set gate"
