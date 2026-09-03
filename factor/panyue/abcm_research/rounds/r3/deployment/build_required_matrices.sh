#!/usr/bin/env bash
# R3 历史部署 wrapper：调用 quant_core.matrix 事实源补齐当轮 matrix。
# 本文件仅作 round 复现记录，不是 raw→matrix 的 canonical 实现。
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "$(cd "$SCRIPT_DIR/../../../../../.." && pwd)"

PY=${PY_BIN:-.venv/bin/python3}
EXP=factor/panyue/abcm_research/exploration
RUNTIME=factor/panyue/abcm_research/exploration/runtime/aliyuncs
ROUND=factor/panyue/abcm_research/rounds/r3
LOG="$ROUND/logs"
TRAINER="$EXP/train_r2.py"
EXPECTED_DATA_ROOT=${AQH_EXPECTED_DATA_ROOT:-/lakebase/panyue/aqh-data}
mkdir -p "$LOG"

export AQH_COMPAT_DIR="$PWD/$RUNTIME"
export PYTHONPATH="$AQH_COMPAT_DIR:$PWD${PYTHONPATH:+:$PYTHONPATH}"

command -v flock >/dev/null || { echo "[matrix-build] 缺 flock" >&2; exit 2; }
exec 8>"$ROUND/build_required_matrices.lock"
flock -n 8 || { echo "[matrix-build] 已有构建进程持锁" >&2; exit 3; }

echo "$$" > "$ROUND/build_required_matrices.pid.tmp"
mv "$ROUND/build_required_matrices.pid.tmp" "$ROUND/build_required_matrices.pid"
echo 255 > "$ROUND/build_required_matrices.exitcode.tmp"
mv "$ROUND/build_required_matrices.exitcode.tmp" "$ROUND/build_required_matrices.exitcode"
on_exit() {
  local rc=$?
  echo "$rc" > "$ROUND/build_required_matrices.exitcode.tmp"
  mv "$ROUND/build_required_matrices.exitcode.tmp" "$ROUND/build_required_matrices.exitcode"
}
trap on_exit EXIT

[[ -x "$PY" ]] || { echo "[matrix-build] Python 不可执行: $PY" >&2; exit 4; }
[[ -L .data ]] || { echo "[matrix-build] .data 不是软链接" >&2; exit 4; }
actual=$(readlink -f .data)
expected=$(readlink -f "$EXPECTED_DATA_ROOT")
[[ -n "$actual" && "$actual" == "$expected" ]] || {
  echo "[matrix-build] 数据根错误: actual=$actual expected=$expected" >&2
  exit 4
}
echo "[matrix-build] personal overlay verified: $actual"

if "$PY" "$TRAINER" data-preflight --path weekly --round r3; then
  echo "[matrix-build] 8 个日频依赖已齐，跳过 daily raw build"
else
  echo "[matrix-build] 补建 high/open/low/circulation_a"
  for name in \
    ricequant_cn_eq_stock_quote_1d_high \
    ricequant_cn_eq_stock_quote_1d_open \
    ricequant_cn_eq_stock_quote_1d_low \
    ricequant_cn_eq_stock_shares_1d_circulation_a
  do
    echo "[matrix-build] build --force $name"
    "$PY" -m quant_core.matrix build "$name" --force
  done
fi

"$PY" "$TRAINER" data-preflight --path weekly --round r3

if "$PY" "$TRAINER" data-preflight --path intraday --round r3; then
  echo "[matrix-build] 48 个 intraday slot 已齐，跳过 1m raw build"
else
  echo "[matrix-build] 一次扫描 1m raw，构建 6 fields × 8 slots"
  "$PY" -m quant_core.matrix build \
    ricequant_cn_cs_quote_30m_high_slot0 --force
fi

for path in weekly daily intraday; do
  "$PY" "$TRAINER" data-preflight --path "$path" --round r3
done

"$PY" -m quant_core.matrix --json audit > "$LOG/matrix_audit_after_build.json"
touch "$ROUND/build_required_matrices.complete"
echo "[matrix-build] COMPLETE: daily 8/8 + intraday 48/48"
