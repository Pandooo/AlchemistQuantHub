#!/usr/bin/env bash
# PRISM-VQ r9 (SPEC.4.34) GPU Pod 启动脚本: 候选一三种时间尺度 × 种子 0–4 共 15 个因子值替换 Alpha158, 接入 r2 模型做非线性合成。
# 模型年 2020–2026 (每年冷启动), 训练起点取训练包 meta 的 train_start (打分首日往后满 20 日回看); 其余设定同 r2_libcat。
# 复用 rounds/r2_lib/deployment/run_lib.sh (MPS / 断点中继 / 重启 / 拼接)。
# 用法 (AQH 根目录, 由 aliyuncs launch 起, 外层用 setpriv 以 panyue uid 运行):
#   bash factor/panyue/prism_vq_research/rounds/r9_tf15/deployment/run_tf15.sh --gpus 0 1 2 3 4 5 6 7 --slots-per-gpu 2
set -uo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "${AQH_ROOT:-$SCRIPT_DIR/../../../../../..}"

RD=factor/panyue/prism_vq_research
PK=$RD/rounds/r9_tf15/cache/pack
PY=${PY_BIN:-/lakebase/envs/torch29-cu128-py310/bin/python}
test -f "$PK/meta.json" -a -f "$PK/feat_raw.npy" || { echo "[r9_tf15] 训练包缺失 ($PK)" >&2; exit 3; }
TS=$("$PY" -c "import json; m = json.load(open('$PK/meta.json')); print(m['train_start'])") || { echo "[r9_tf15] 训练包 meta 无 train_start" >&2; exit 3; }
END=$("$PY" -c "import json; print(json.load(open('$PK/meta.json'))['common_end'])")
export ROUND=r9_tf15
export PRISM_R2_TRAIN_START="$TS"
unset PRISM_R2_SEEDS PRISM_R2_MAX_EPOCHS PRISM_COMPRESS PRISM_FEATURE_MIN_DAYS PRISM_FEATURE_MIN_DAYS_GROUP
echo "[r9_tf15] 训练起点 $TS, 特征共同末日 $END (之后的预测由评价脚本截掉)"
# YEARS 可只训部分模型年 (用户 2026-12-02: 先训 2020–2025, 2026 待 30 分钟线延伸后补)
YEARS=${YEARS:-"2020 2021 2022 2023 2024 2025 2026"}
echo "[r9_tf15] 模型年 $YEARS"
# shellcheck disable=SC2086
exec bash "$RD/rounds/r2_lib/deployment/run_lib.sh" --configs h05_l20 --variants style6 --years $YEARS "$@"
