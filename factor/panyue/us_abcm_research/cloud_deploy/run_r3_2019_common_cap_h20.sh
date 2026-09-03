#!/usr/bin/env bash
# US ABCM 0.3.31: common stocks + log-cap early-stop R2 + 20-group diagnostics on NVIDIA H20.
# Scope: daily / 2019 pre-roll / S1=990203 / baseline 16 alpha + 16 risk.
set -euo pipefail

cd "$(dirname "$0")/../../../.."

EXP=factor/panyue/us_abcm_research/exploration
CLOUD=factor/panyue/us_abcm_research/cloud_deploy
ROUND=factor/panyue/us_abcm_research/rounds/r3
TRAINER="$EXP/train_r1.py"
REPORTER="$EXP/render_common_cap_training_report.py"
DQ_VALIDATOR="$CLOUD/validate_required_matrices.py"
DEPLOY_SETTINGS="$CLOUD/settings.aliyuncs.yaml"
SUITE=common_stock_logcap_r2_v0329
CANDIDATE=common_logcap_r2
VARIANT=us_abcm_daily_r3_ohlcv_ohlc4_ex_atri
SEED=990203
RUN_ID=${AQH_US_R3_COMMON_CAP_RUN_ID:-$(date +%Y%m%dT%H%M%S)}
RUN_STATE_DIR=${AQH_US_R3_COMMON_CAP_STATE_DIR:-$ROUND/logs/common_cap_v0331_h20_$RUN_ID}
LOG="$RUN_STATE_DIR"
DQ_REPORT_ROOT="logs/dq_reports/us_abcm_r3_common_cap_h20_$RUN_ID"
PACK="$ROUND/cache/$SUITE/lookback_30/pack_$VARIANT.pt"
CKPT_ROOT="$ROUND/checkpoints/stage1_diagnostic/$SUITE/$CANDIDATE/$VARIANT/2019"
CHECKPOINT="$CKPT_ROOT/seed_$SEED.pt"
EPOCH_METRICS="$CKPT_ROOT/seed_$SEED.epoch_metrics.jsonl"
DIAGNOSTIC_ROOT="$ROUND/results/stage1_diagnostic/$SUITE/$CANDIDATE/$VARIANT/2019"
DIAGNOSTIC_SUMMARY="$DIAGNOSTIC_ROOT/diagnostic_summary_seed_$SEED.json"
GROUP_ROOT="$DIAGNOSTIC_ROOT/group_diagnostics"
REPORT_HTML="$DIAGNOSTIC_ROOT/common_stock_logcap_training_report.html"

if [[ -z "${PY_BIN:-}" ]]; then
  echo "[common-cap-v0331-h20] 必须显式设置 PY_BIN=/lakebase/panyue/aqh/.venv/bin/python3" >&2
  exit 2
fi
if [[ "$PY_BIN" = /* ]]; then PY="$PY_BIN"; else PY="$PWD/$PY_BIN"; fi
[[ -x "$PY" ]] || { echo "[common-cap-v0331-h20] PY_BIN 不可执行: $PY" >&2; exit 2; }

PROJECT_REAL=$(readlink -f "$PWD" || true)
PY_PARENT=$(cd "$(dirname "$PY")" && pwd -P)
PY_PATH="$PY_PARENT/$(basename "$PY")"
case "$PROJECT_REAL" in /lakebase/panyue/*) ;; *) echo "[common-cap-v0331-h20] 项目不在个人 Lakebase: $PROJECT_REAL" >&2; exit 4;; esac
case "$PY_PATH" in "$PROJECT_REAL"/.venv/*) ;; *) echo "[common-cap-v0331-h20] Python 不在当前项目 .venv: $PY_PATH" >&2; exit 4;; esac

export AQH_COMPAT_DIR="$PWD/$CLOUD"
export PYTHONPATH="$AQH_COMPAT_DIR:$PWD${PYTHONPATH:+:$PYTHONPATH}"
export AQH_US_ABCM_ALLOW_TRAINING=1
export CUDA_DEVICE_ORDER=PCI_BUS_ID

for command_name in cmp flock nvidia-smi readlink sha256sum; do
  command -v "$command_name" >/dev/null || { echo "[common-cap-v0331-h20] 缺命令: $command_name" >&2; exit 2; }
done
mkdir -p "$ROUND" "$LOG" "$DQ_REPORT_ROOT" "$DIAGNOSTIC_ROOT"
exec 9>"$ROUND/run_r3_2019_common_cap_v0331_h20.lock"
flock -n 9 || { echo "[common-cap-v0331-h20] 已有同口径 H20 master 持锁" >&2; exit 3; }

printf '%s\n' "$$" > "$RUN_STATE_DIR/master.pid.tmp"
mv "$RUN_STATE_DIR/master.pid.tmp" "$RUN_STATE_DIR/master.pid"
printf '255\n' > "$RUN_STATE_DIR/master.exitcode.tmp"
mv "$RUN_STATE_DIR/master.exitcode.tmp" "$RUN_STATE_DIR/master.exitcode"
on_exit() {
  local rc=$?
  trap - EXIT INT TERM
  printf '%s\n' "$rc" > "$RUN_STATE_DIR/master.exitcode.tmp"
  mv "$RUN_STATE_DIR/master.exitcode.tmp" "$RUN_STATE_DIR/master.exitcode"
  exit "$rc"
}
trap 'exit 130' INT TERM
trap on_exit EXIT

echo "[common-cap-v0331-h20] run_id=$RUN_ID python=$PY state=$RUN_STATE_DIR"
if [[ ! -f config/settings.yaml ]] || ! cmp -s "$DEPLOY_SETTINGS" config/settings.yaml; then
  echo "[common-cap-v0331-h20] config/settings.yaml 必须与 H20 部署配置一致" >&2
  exit 4
fi

EXPECTED_DATA_ROOT=${AQH_EXPECTED_DATA_ROOT:-/lakebase/panyue/aqh-data}
[[ -L .data ]] || { echo "[common-cap-v0331-h20] .data 必须是 Lakebase overlay 软链接" >&2; exit 4; }
DATA_LINK=$(readlink .data || true)
[[ "$DATA_LINK" == "../aqh-data" ]] || { echo "[common-cap-v0331-h20] .data 必须指向 ../aqh-data，实际=$DATA_LINK" >&2; exit 4; }
DATA_REAL=$(readlink -f .data || true)
EXPECTED_DATA_ROOT=$(readlink -f "$EXPECTED_DATA_ROOT" || true)
[[ -n "$DATA_REAL" && "$DATA_REAL" == "$EXPECTED_DATA_ROOT" ]] || {
  echo "[common-cap-v0331-h20] .data 指向错误: actual=$DATA_REAL expected=$EXPECTED_DATA_ROOT" >&2
  exit 4
}
case "$DATA_REAL" in /lakebase/panyue/*) ;; *) echo "[common-cap-v0331-h20] .data 不在个人 Lakebase: $DATA_REAL" >&2; exit 4;; esac
[[ -d .data/matrix ]] || { echo "[common-cap-v0331-h20] matrix 目录不存在" >&2; exit 4; }

"$PY" -c 'import datetime, os, pathlib, sitecustomize, sys; project=pathlib.Path.cwd().resolve(); assert pathlib.Path(sys.prefix).resolve() == (project/".venv").resolve(); expected=(pathlib.Path(os.environ["AQH_COMPAT_DIR"])/"sitecustomize.py").resolve(); assert pathlib.Path(sitecustomize.__file__).resolve() == expected; assert datetime.UTC is datetime.timezone.utc; import numpy,pandas,pyarrow,sqlalchemy,torch,yaml; assert sys.version_info[:2] == (3,10); assert numpy.__version__ == "1.26.4"; assert pandas.__version__ == "2.2.3"; assert pyarrow.__version__ == "18.1.0"; assert sqlalchemy.__version__ == "2.0.49"; assert torch.__version__ == "2.3.0.3.post1+cu121"; assert torch.version.cuda == "12.1"; print("[common-cap-v0331-h20] runtime packages PASS",sys.version.split()[0],torch.__version__)'

mapfile -t GPU_INFO < <(nvidia-smi --query-gpu=index,name,uuid,memory.total --format=csv,noheader)
[[ "${#GPU_INFO[@]}" -eq 2 ]] || { echo "[common-cap-v0331-h20] 要求恰好 2 张 GPU，实际=${#GPU_INFO[@]}" >&2; exit 4; }
for line in "${GPU_INFO[@]}"; do
  [[ "$line" == *"H20"* ]] || { echo "[common-cap-v0331-h20] 非 H20: $line" >&2; exit 4; }
done
GPU_COMPUTE=$(nvidia-smi --query-compute-apps=pid,process_name,used_gpu_memory --format=csv,noheader,nounits)
[[ -z "$GPU_COMPUTE" ]] || { echo "[common-cap-v0331-h20] GPU 已有计算进程，拒绝叠加:" >&2; printf '%s\n' "$GPU_COMPUTE" >&2; exit 4; }

"$PY" - <<'PY'
import torch
assert torch.cuda.is_available(), "CUDA unavailable"
assert torch.cuda.device_count() == 2, torch.cuda.device_count()
for index in range(2):
    name = torch.cuda.get_device_name(index)
    assert "H20" in name, (index, name)
    assert torch.cuda.get_device_capability(index) >= (9, 0)
    value = (torch.ones(32, 32, device=index) @ torch.ones(32, 32, device=index)).sum()
    assert float(value.cpu()) == 32768.0
print("[common-cap-v0331-h20] two-card CUDA smoke PASS")
PY

# The single authorized candidate uses physical GPU0. GPU1 deliberately stays idle.
export CUDA_VISIBLE_DEVICES=0
"$PY" -c 'import torch; assert torch.cuda.device_count()==1; name=torch.cuda.get_device_name(0); assert "H20" in name, name; print("[common-cap-v0331-h20] training device",name)'

MOUNT_RESTARTS_BEFORE=unavailable
if command -v systemctl >/dev/null && systemctl show lakebase-mount.service >/dev/null 2>&1; then
  MOUNT_RESTARTS_BEFORE=$(systemctl show lakebase-mount.service -p NRestarts --value)
fi
{
  date -Is
  "$PY" -VV
  "$PY" -c 'import numpy,pandas,pyarrow,torch; print("numpy",numpy.__version__); print("pandas",pandas.__version__); print("pyarrow",pyarrow.__version__); print("torch",torch.__version__,torch.version.cuda); print("visible_devices",[torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())])'
  nvidia-smi --query-gpu=index,name,uuid,driver_version,memory.total --format=csv,noheader
  sha256sum "$0" "$TRAINER" "$EXP/factor_r1.py" "$EXP/factor.py" "$REPORTER" "$DQ_VALIDATOR" factor/panyue/us_abcm_research/SPEC.md
} > "$LOG/environment.txt.tmp"
mv "$LOG/environment.txt.tmp" "$LOG/environment.txt"

echo "[common-cap-v0331-h20] 1/6 data gates: five OHLCV + repaired cap + current identity"
"$PY" "$TRAINER" data-preflight --path daily --round r3 --ablation "$CANDIDATE" \
  --require-start 2006-01-04 --require-through 2019-12-31 2>&1 | tee "$LOG/data_preflight.log"
"$PY" "$DQ_VALIDATOR" --matrix-root .data/matrix --report-root "$DQ_REPORT_ROOT" \
  --required-through 2019-12-31 --expected-required-sessions 3522 2>&1 | tee "$LOG/full_matrix_dq.log"

echo "[common-cap-v0331-h20] 2/6 selftest and actual-data KNN CPU/CUDA parity"
"$PY" "$TRAINER" selftest --path daily --round r3 --ablation "$CANDIDATE" 2>&1 | tee "$LOG/selftest.log"
"$PY" "$TRAINER" knn-parity --path daily --round r3 --ablation "$CANDIDATE" \
  --require-start 2006-01-04 --require-through 2019-12-31 \
  --end 2018-12-31 --days 520 --max-symbols 300 2>&1 | tee "$LOG/knn_parity.log"

echo "[common-cap-v0331-h20] 3/6 isolated pack build/verification"
if [[ -f "$PACK" ]]; then
  "$PY" "$TRAINER" verify-pack --path daily --round r3 --ablation "$CANDIDATE" \
    --output "$LOG/pack_verification.json"
else
  "$PY" "$TRAINER" build-pack --path daily --round r3 --ablation "$CANDIDATE" \
    --require-start 2006-01-04 --require-through 2019-12-31 --knn-device cuda \
    2>&1 | tee "$LOG/build_pack.log"
  "$PY" "$TRAINER" verify-pack --path daily --round r3 --ablation "$CANDIDATE" \
    --output "$LOG/pack_verification.json"
fi

echo "[common-cap-v0331-h20] 4/6 actual-data P14 smoke"
"$PY" "$TRAINER" smoke --path daily --round r3 --ablation "$CANDIDATE" \
  --year 2019 --max-symbols 300 --max-epochs 2 --max-train-days 60 --device cuda:0 \
  2>&1 | tee "$LOG/smoke.log"

echo "[common-cap-v0331-h20] 5/6 full 2019/S1 training and immediate inference"
"$PY" "$TRAINER" dag --path daily --round r3 --ablation "$CANDIDATE" \
  --years 2019 --seeds "$SEED" --max-parallel 1 --device cuda:0 2>&1 | tee "$LOG/dag.log"
"$PY" "$TRAINER" verify --path daily --round r3 --ablation "$CANDIDATE" \
  --years 2019 --seeds "$SEED" 2>&1 | tee "$LOG/verify.log"
"$PY" "$TRAINER" diagnostic-infer --path daily --round r3 --ablation "$CANDIDATE" \
  --year 2019 --seeds "$SEED" --device cuda:0 2>&1 | tee "$LOG/diagnostic_infer.log"

echo "[common-cap-v0331-h20] 6/6 HTML report and strict research-only boundary"
[[ -s "$CHECKPOINT" && -s "$EPOCH_METRICS" && -s "$DIAGNOSTIC_SUMMARY" && -s "$GROUP_ROOT/summary.json" ]] || { echo "[common-cap-v0331-h20] 训练/推理/分组产物缺失" >&2; exit 4; }
for mode in month_end week_end; do
  for artifact in group_nav group_returns long_short_nav long_short_returns turnover period_audit membership; do
    [[ -s "$GROUP_ROOT/$mode/$artifact.parquet" ]] || { echo "[common-cap-v0331-h20] 分组产物缺失: $mode/$artifact" >&2; exit 4; }
  done
done
"$PY" "$REPORTER" --epoch-metrics "$EPOCH_METRICS" --checkpoint "$CHECKPOINT" \
  --diagnostic-summary "$DIAGNOSTIC_SUMMARY" --group-root "$GROUP_ROOT" \
  --pack-verification "$LOG/pack_verification.json" \
  --environment "$LOG/environment.txt" --seed "$SEED" --output "$REPORT_HTML" \
  2>&1 | tee "$LOG/report.log"
[[ -s "$REPORT_HTML" && -s "${REPORT_HTML%.html}.json" ]] || { echo "[common-cap-v0331-h20] HTML/JSON 报告缺失" >&2; exit 4; }
[[ ! -e "$ROUND/results/stage1_serving/$VARIANT/2019" ]] || { echo "[common-cap-v0331-h20] 禁止出现 2019 serving" >&2; exit 4; }

MOUNT_RESTARTS_AFTER=$MOUNT_RESTARTS_BEFORE
if [[ "$MOUNT_RESTARTS_BEFORE" != unavailable ]]; then
  MOUNT_RESTARTS_AFTER=$(systemctl show lakebase-mount.service -p NRestarts --value)
  [[ "$MOUNT_RESTARTS_AFTER" == "$MOUNT_RESTARTS_BEFORE" ]] || { echo "[common-cap-v0331-h20] Lakebase 重启计数增长: $MOUNT_RESTARTS_BEFORE->$MOUNT_RESTARTS_AFTER" >&2; exit 4; }
fi
printf '%s\n' "$REPORT_HTML" > "$LOG/report_path.txt.tmp"
mv "$LOG/report_path.txt.tmp" "$LOG/report_path.txt"
echo "[common-cap-v0331-h20] COMPLETE report=$REPORT_HTML mount_restarts=$MOUNT_RESTARTS_BEFORE->$MOUNT_RESTARTS_AFTER"
