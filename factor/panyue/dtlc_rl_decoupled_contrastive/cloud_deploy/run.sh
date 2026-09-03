#!/bin/bash
# DTLC_RL cloud train orchestration (v0.3.5 staged alignment).
#
# Default resumes round r2. After each trained factor it immediately infers that
# factor, runs the standard backtest, and regenerates its anchor card.
#
# Overrides:
#   AQH_DTLC_TRAIN_FACTORS="BETA_TCN THETA_RESMLP DTLC_LINEAR DTLC_RL"
#   AQH_DTLC_BASE_ROUND="r2"
#   AQH_DTLC_SEEDS="0 1"
set -uo pipefail

WORK="/home/featurize/work/aqh"
CODE="$WORK/code"
cd "$CODE" || exit 1

if [ -z "${PY_BIN:-}" ]; then
    if [ -f "$WORK/PY_BIN" ] && [ -x "$(cat "$WORK/PY_BIN")" ]; then PY_BIN="$(cat "$WORK/PY_BIN")"
    elif [ -x "$WORK/envs/aqh-system-site/bin/python" ]; then PY_BIN="$WORK/envs/aqh-system-site/bin/python"
    elif [ -x "/environment/miniconda3/bin/python" ]; then PY_BIN="/environment/miniconda3/bin/python"
    else PY_BIN="python3"; fi
fi

if [ -f "$WORK/SMOKE_FLAG" ]; then
    SMOKE=1
    MODE=smoke
    DEFAULT_BASE_ROUND="r2_smoke"
else
    SMOKE=0
    MODE=full
    DEFAULT_BASE_ROUND="r2"
fi

BASE_ROUND="${AQH_DTLC_BASE_ROUND:-$DEFAULT_BASE_ROUND}"
TRAIN_FACTORS="${AQH_DTLC_TRAIN_FACTORS:-ALPHA_TRANSFORMER DTLC_LINEAR DTLC_RL}"
STAGE_EVAL="${AQH_DTLC_STAGE_EVAL:-1}"
SEEDS="${AQH_DTLC_SEEDS:-}"
FPY="factor/panyue/dtlc_rl_decoupled_contrastive/exploration/factor.py"
SPEC="factor/panyue/dtlc_rl_decoupled_contrastive/SPEC.md"
ANCHOR_BUILDER="factor/panyue/dtlc_rl_decoupled_contrastive/exploration/build_anchor_alignment.py"
RESDIR="$WORK/results/dtlc_rl_decoupled_contrastive"
mkdir -p "$RESDIR"

TAG=""
[ -n "$SEEDS" ] && TAG="_seeds$(echo "$SEEDS" | tr ' ' '-')"
LOG="$RESDIR/train_${MODE}_${BASE_ROUND}${TAG}_$(date +%Y%m%d_%H%M%S).log"
export PYTHONPATH="$CODE:${PYTHONPATH:-}"
export PYTHONUNBUFFERED=1
export PY_BIN SMOKE MODE BASE_ROUND TRAIN_FACTORS STAGE_EVAL SEEDS FPY SPEC ANCHOR_BUILDER CODE WORK RESDIR

(
  set -uo pipefail

  if [ "$SMOKE" = "1" ]; then
      export AQH_DTLC_SMOKE=1
      EXTRA_ARGS=(--start 2024-01-01 --end 2024-06-30)
  else
      EXTRA_ARGS=()
  fi

  gpu_used_mb() {
      local used
      used="$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits 2>/dev/null | head -1 || true)"
      used="${used//[^0-9]/}"
      [ -n "$used" ] && echo "$used" || echo 0
  }

  progress() {
      local path="$1"; shift
      local stage="$1"
      printf '{"stage":"%s","round":"%s","seed":"%s","ts":"%s","gpu_used_mb":%s}\n' \
          "$stage" "${CURRENT_ROUND_NAME:-unknown}" "${AQH_DTLC_SEED:-legacy}" \
          "$(date -Iseconds)" "$(gpu_used_mb)" > "$path"
  }

  valid_ckpt_set() {
      local dir="$1"; local expected_version="$2"; local min_count="${3:-7}"
      "$PY_BIN" - "$dir" "$expected_version" "$min_count" <<'PY'
import pathlib
import sys

ckpt_dir = pathlib.Path(sys.argv[1])
expected = int(sys.argv[2])
min_count = int(sys.argv[3])
if not ckpt_dir.is_dir():
    print(f"[DTLC] ckpt dir missing: {ckpt_dir}")
    raise SystemExit(1)
paths = sorted(
    p for p in ckpt_dir.glob("year_*.pt")
    if ".epoch_cache" not in p.name
)
if len(paths) < min_count:
    print(f"[DTLC] ckpt count insufficient {ckpt_dir}: {len(paths)} < {min_count}")
    raise SystemExit(1)
try:
    import torch
except Exception as exc:
    print(f"[DTLC] torch import failed while checking ckpt version: {exc}")
    raise SystemExit(1)

bad = []
for path in paths:
    try:
        try:
            payload = torch.load(path, map_location="cpu", weights_only=False)
        except TypeError:
            payload = torch.load(path, map_location="cpu")
    except Exception as exc:
        bad.append(f"{path.name}: load failed {exc}")
        continue
    actual = payload.get("ckpt_version") if isinstance(payload, dict) else None
    if actual != expected:
        bad.append(f"{path.name}: {actual} != {expected}")
if bad:
    print(f"[DTLC] ckpt version invalid {ckpt_dir}: " + "; ".join(bad[:8]))
    raise SystemExit(1)
raise SystemExit(0)
PY
  }

  contains_factor() {
      local needle="$1"; shift
      local item
      for item in "$@"; do
          [ "$item" = "$needle" ] && return 0
      done
      return 1
  }

  stage_eval() {
      local factor_code="$1"; local round_rel="$2"; local progress_file="$3"
      if [ "$STAGE_EVAL" != "1" ]; then
          return 0
      fi
      local rf_eval=(agent/skills/factor/backtest/scripts/run_factor.py
          --factor-py "$FPY"
          --round-dir "$round_rel"
          --spec-md "$SPEC"
          --overwrite
      )
      if [ "${#EXTRA_ARGS[@]}" -gt 0 ]; then
          rf_eval+=("${EXTRA_ARGS[@]}")
      fi

      progress "$progress_file" "infer_$factor_code"
      echo "[$(date)] ====== staged infer $factor_code (ROUND=${CURRENT_ROUND_NAME}) ======"
      DTLC_PHASE=infer_only "$PY_BIN" "${rf_eval[@]}" --filter-exact "$factor_code" || {
          echo "[FAIL] staged infer $factor_code"
          return 21
      }

      progress "$progress_file" "backtest_$factor_code"
      echo "[$(date)] ====== staged backtest $factor_code (ROUND=${CURRENT_ROUND_NAME}) ======"
      "$PY_BIN" agent/skills/factor/backtest/scripts/run_backtest.py \
          --round-dir "$round_rel" \
          --factor-py "$FPY" \
          --spec-md "$SPEC" \
          --filter-exact "$factor_code" || {
          echo "[FAIL] staged backtest $factor_code"
          return 22
      }

      if [ -f "$ANCHOR_BUILDER" ]; then
          progress "$progress_file" "align_$factor_code"
          echo "[$(date)] ====== staged anchor alignment $factor_code (ROUND=${CURRENT_ROUND_NAME}) ======"
          "$PY_BIN" "$ANCHOR_BUILDER" --round-dir "$round_rel" --factors "$factor_code" || {
              echo "[WARN] staged anchor alignment failed for $factor_code"
          }
      fi
  }

  run_chain() {
      local round_name="$1"; local progress_file="$2"
      CURRENT_ROUND_NAME="$round_name"
      local round_rel="factor/panyue/dtlc_rl_decoupled_contrastive/rounds/$round_name"
      local round_abs="$CODE/$round_rel"
      export AQH_FACTOR_ROUND_DIR="$round_abs"
      export AQH_DTLC_RUNTIME_DIR="$round_abs/runtime"
      mkdir -p "$AQH_FACTOR_ROUND_DIR/checkpoints" "$AQH_DTLC_RUNTIME_DIR"

      local rf=(agent/skills/factor/backtest/scripts/run_factor.py
          --factor-py "$FPY"
          --round-dir "$round_rel"
          --spec-md "$SPEC"
          --overwrite
      )
      if [ "${#EXTRA_ARGS[@]}" -gt 0 ]; then
          rf+=("${EXTRA_ARGS[@]}")
      fi

      read -r -a train_arr <<< "$TRAIN_FACTORS"
      deps_to_prepend=()
      if ! valid_ckpt_set "$AQH_FACTOR_ROUND_DIR/checkpoints/beta" 4; then
          deps_to_prepend+=("BETA_TCN")
      fi
      if ! valid_ckpt_set "$AQH_FACTOR_ROUND_DIR/checkpoints/alpha" 5; then
          deps_to_prepend+=("ALPHA_TRANSFORMER")
      fi
      if ! valid_ckpt_set "$AQH_FACTOR_ROUND_DIR/checkpoints/theta" 4; then
          deps_to_prepend+=("THETA_RESMLP")
      fi
      if contains_factor "DTLC_RL" "${train_arr[@]}" && ! valid_ckpt_set "$AQH_FACTOR_ROUND_DIR/checkpoints/dtlc_linear" 5; then
          deps_to_prepend+=("DTLC_LINEAR")
      fi
      if [ "${#deps_to_prepend[@]}" -gt 0 ]; then
          new_train_arr=()
          local dep
          for dep in "${deps_to_prepend[@]}"; do
              if ! contains_factor "$dep" "${train_arr[@]}" && ! contains_factor "$dep" "${new_train_arr[@]}"; then
                  new_train_arr+=("$dep")
              fi
          done
          train_arr=("${new_train_arr[@]}" "${train_arr[@]}")
      fi

      progress "$progress_file" "start"
      echo "[$(date)] === DTLC v0.3.5 chain ROUND=$round_rel SEED=${AQH_DTLC_SEED:-legacy} PY_BIN=$PY_BIN ==="
      echo "[$(date)] train_factors=${train_arr[*]} stage_eval=$STAGE_EVAL"
      nvidia-smi || true
      "$PY_BIN" -c "import torch; print('torch', torch.__version__, 'cuda', torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'NO_CUDA')"

      local factor_code
      for factor_code in "${train_arr[@]}"; do
          progress "$progress_file" "train_$factor_code"
          echo "[$(date)] ====== train $factor_code (ROUND=$round_name) ======"
          DTLC_PHASE=train_only "$PY_BIN" "${rf[@]}" --filter-exact "$factor_code" || {
              echo "[FAIL] $factor_code"
              return 12
          }
          stage_eval "$factor_code" "$round_rel" "$progress_file" || return $?
      done

      progress "$progress_file" "infer_all"
      echo "[$(date)] ====== infer score (6 classes, ROUND=$round_name) ======"
      DTLC_PHASE=infer_only "$PY_BIN" "${rf[@]}" || {
          echo "[FAIL] infer"
          return 13
      }

      progress "$progress_file" "backtest_all"
      echo "[$(date)] ====== backtest all (ROUND=$round_name) ======"
      "$PY_BIN" agent/skills/factor/backtest/scripts/run_backtest.py \
          --round-dir "$round_rel" \
          --factor-py "$FPY" \
          --spec-md "$SPEC" || echo "[WARN] backtest non-zero, score/checkpoint may still exist"

      if [ -f "$ANCHOR_BUILDER" ]; then
          progress "$progress_file" "align_all"
          "$PY_BIN" "$ANCHOR_BUILDER" --round-dir "$round_rel" || echo "[WARN] final anchor alignment failed"
      fi
      "$PY_BIN" -m quant_core.runtime.checkpoint_registry "$AQH_FACTOR_ROUND_DIR/checkpoints" 2>/dev/null || true
      progress "$progress_file" "done"
      echo "[$(date)] ====== CHAIN_DONE ($round_name) ======"
  }

  if [ -n "$SEEDS" ]; then
      for seed in $SEEDS; do
          export AQH_DTLC_SEED="$seed"
          run_chain "${BASE_ROUND}_s${seed}" "$RESDIR/progress_${MODE}_${BASE_ROUND}_s${seed}.json" || echo "[FAIL] seed=$seed chain failed, continue next seed"
      done
  else
      unset AQH_DTLC_SEED || true
      run_chain "$BASE_ROUND" "$RESDIR/progress_${MODE}_${BASE_ROUND}.json"
  fi

  echo "[$(date)] ====== TRAIN_DONE (all) ======"
) > "$LOG" 2>&1 &

echo "STARTED PID=$! MODE=$MODE ROUND=$BASE_ROUND TRAIN_FACTORS=\"$TRAIN_FACTORS\" STAGE_EVAL=$STAGE_EVAL SEEDS=${SEEDS:-none} LOG=$LOG"
