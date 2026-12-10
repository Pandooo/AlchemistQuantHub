#!/bin/zsh
# 平滑档补档链路: 等 score 跑完 → 校验 → 软链进 r65/r66 → 20 组回测 → 报完成
# 每步都校验前置条件 (经验: chain-script-copy-precondition)
set -o pipefail
cd /Volumes/panyue_ssd/Projects/AlchemistQuantHub || exit 1
PY=.venv/bin/python3; FD=factor/panyue/l2_cancel_rhythm/rounds; LOG=logs/runs/smooth_chain.out
say(){ echo "[$(date '+%F %T')] $*" | tee -a $LOG }

say "① 等 score 跑完"
while [[ $(pgrep -f "[s]core_smooth.py" | grep -c .) -gt 0 ]]; do sleep 60; done
N=$(ls $FD/r68/factors/*/score.parquet 2>/dev/null | wc -l | tr -d ' ')
say "   score 落地 $N / 326"
[[ $N -lt 320 ]] && { say "★ score 不足 320, 中止 (查 logs/runs/score_sm_*.log)"; exit 1 }

say "② 软链进 r65 / r66"
$PY - <<'PYEOF'
import pathlib, os, json
FD = pathlib.Path("factor/panyue/l2_cancel_rhythm/rounds")
codes = sorted(d.name for d in (FD / "r68" / "factors").iterdir() if (d / "score.parquet").exists())
n = 0
for rd in ("r65", "r66"):
    for c in codes:
        d = FD / rd / "factors" / c; d.mkdir(parents=True, exist_ok=True)
        for f in ("score.parquet", "score_params.json", "coverage_series.parquet"):
            s = (FD / "r68" / "factors" / c / f).resolve()
            if s.exists() and not (d / f).exists(): os.symlink(s, d / f); n += 1
print(f"   软链 {n} 个文件, {len(codes)} 个因子 × 2 域")
PYEOF

say "③ 20 组回测 (4 分片 × 2 域)"
for i in 0 1 2 3; do
  nohup nice -n 10 $PY logs/runs/sweep_bt.py --round-dir $FD/r65 --universe all_market --prefix L2C3_ --shard $i/4 --n-groups 20 > logs/runs/r65_sm_$i.log 2>&1 &
done
wait
say "   全市场完成: $(ls $FD/r65/factors/*/summary.parquet | wc -l | tr -d ' ')"
for i in 0 1 2 3; do
  nohup nice -n 10 $PY logs/runs/sweep_bt.py --round-dir $FD/r66 --universe csi1000 --prefix L2C3_ --shard $i/4 --n-groups 20 > logs/runs/r66_sm_$i.log 2>&1 &
done
wait
say "④ 完成: r65 $(ls $FD/r65/factors/*/summary.parquet | wc -l | tr -d ' ') / r66 $(ls $FD/r66/factors/*/summary.parquet | wc -l | tr -d ' ') (目标 678)"
