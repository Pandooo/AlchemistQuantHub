#!/usr/bin/env bash
# MIX 科技三版只推断 (SPEC.4.42 科技域成员缺口修复): 检查点已复制到 *_r 轮次, 训练器只预测 2026 年。
set -u
J=/lakebase/panyue/aqh/logs/jobs/tmt-repair-1207
cd /lakebase/panyue/aqh/logs/runs/tmt/code_r || exit 9
export PRISM_R2_PROJECT=/lakebase/panyue/aqh/factor/panyue/prism_vq_research
export CUDA_VISIBLE_DEVICES=1 OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 PYTHONUNBUFFERED=1 PYTORCH_ALLOC_CONF=expandable_segments:True
PY=/lakebase/envs/torch29-cu128-py310/bin/python
for r in tmt_d_r tmt_w5_r tmt_m30_r; do for s in 0 1 2 3 4; do
  echo "START $r s$s $(date +%T)"
  "$PY" train_r4.py seed --round "$r" --year 2026 --seed "$s" --device cuda:0
  echo "END $r s$s rc=$? $(date +%T)"
done; done
echo 0 > "$J/run.exitcode"
