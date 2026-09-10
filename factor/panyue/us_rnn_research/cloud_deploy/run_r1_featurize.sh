#!/usr/bin/env bash
# us_rnn_research r1 baseline — Featurize 远端训练入口 (研究员手写资产, 非 pack.py 产物)
#
# 调度: 3 个 seed **各跑完整年链**, 进程间完全独立 —— seed A 的 2020 只 warm-start 自
# seed A 的 2019, 不跨 seed 依赖。故 3 进程同卡并行, 年链在进程内串行。
#
# ★ 必须开 CUDA MPS: 不开时同卡多进程是时间片轮转, 并行**零增益** (SKILL §3.5 实测
#   RTX 5090: 3 并发无 MPS 0.91×, 开 MPS 1.615×)。
#
# P14: 中断后重跑同一命令即自动从 .resume.pt 续训, 不会从 ep1 重来。
set -euo pipefail

REMOTE_BASE="${REMOTE_BASE:-/home/featurize/work/aqh}"
CODE_DIR="$REMOTE_BASE/code"
RESEARCH="$CODE_DIR/factor/panyue/us_rnn_research"
ROUND_DIR="$RESEARCH/rounds/r1"
LOG_DIR="$ROUND_DIR/logs"
PACK="$ROUND_DIR/cache/pack_us_rnn_weekly_r1_ohlcv_ohlc4_logcap.pt"
# ★ 必须用 aqh-5090 环境: RTX 5090 是 Blackwell (sm_120), 而系统 python (torch 2.2.2+cu121)
# 与 envs/aqh-system-site (2.5.1+cu121) 的 arch list 都只到 sm_90 —— 实测系统 python 跑
# `torch.randn(...,device="cuda") @ x` 直接 RuntimeError: no kernel image is available。
# envs/aqh-5090 是 torch 2.8.0+cu128, arch list 含 sm_100/sm_120。远端 PY_BIN 文件也指向它。
PY="${PY:-$REMOTE_BASE/envs/aqh-5090/bin/python3}"
SEEDS=(990203 3407 1729)
LAMBDA_MSE="${LAMBDA_MSE:-1.0}"

mkdir -p "$LOG_DIR"

echo "=== 前置检查 ==="
[ -f "$PACK" ] || { echo "❌ pack 缺失: $PACK"; exit 1; }
echo "pack: $(du -h "$PACK" | cut -f1)"
"$PY" - <<'PYCHK'
import sys, torch
print("torch", torch.__version__, "| arch list:", torch.cuda.get_arch_list())
if not torch.cuda.is_available():
    sys.exit("❌ CUDA 不可用")
cap = torch.cuda.get_device_capability(0)
arch = f"sm_{cap[0]}{cap[1]}"
print("设备:", torch.cuda.get_device_name(0), "|", arch)
if arch not in torch.cuda.get_arch_list():
    sys.exit(f"❌ torch 不含 {arch} kernel —— 换 envs/aqh-5090 (torch 2.8.0+cu128)")
x = torch.randn(2048, 2048, device="cuda")
print("kernel 实测 OK:", round(float((x @ x).sum()), 2))
PYCHK
nvidia-smi --query-gpu=name,memory.total,memory.used --format=csv,noheader

echo "=== 启用 CUDA MPS ==="
export CUDA_MPS_PIPE_DIRECTORY=/tmp/nvidia-mps
export CUDA_MPS_LOG_DIRECTORY=/tmp/nvidia-mps-log
mkdir -p "$CUDA_MPS_PIPE_DIRECTORY" "$CUDA_MPS_LOG_DIRECTORY"
pgrep -f nvidia-cuda-mps-control >/dev/null || nvidia-cuda-mps-control -d
sleep 2
pgrep -af nvidia-cuda-mps-control || { echo "❌ MPS control 未启动"; exit 1; }
echo "★ MPS control 已起; 训练进程连上后 pgrep -af nvidia-cuda-mps-server 才会有输出"

echo "=== selftest (合成数据, 秒级) ==="
cd "$RESEARCH/exploration"
"$PY" train.py selftest

echo "=== 启动 ${#SEEDS[@]} seed 并行年链 (2019 pre-roll → 2020-2026) ==="
pids=()
for seed in "${SEEDS[@]}"; do
    log="$LOG_DIR/train_seed${seed}.log"
    echo "  seed=$seed → $log"
    nohup "$PY" train.py train \
        --seed "$seed" \
        --lambda-mse "$LAMBDA_MSE" \
        --device cuda \
        > "$log" 2>&1 &
    pids+=($!)
    sleep 5          # 错开启动, 避免三个进程同时加载 2.11 GB pack 打爆内存
done

echo "=== 等待 (PID: ${pids[*]}) ==="
echo "监控: tail -f $LOG_DIR/train_seed990203.log"
echo "吞吐判据: 单 ep 墙钟耗时 (SKILL §3.5) —— 3 并发开 MPS 应显著优于 3×单进程耗时"
fail=0
for pid in "${pids[@]}"; do
    wait "$pid" || { echo "❌ PID $pid 非零退出"; fail=1; }
done

echo "=== checkpoint 清点 ==="
find "$ROUND_DIR/checkpoints" -name "year*.pt" ! -name "*.resume.pt" ! -name "*.smoke.pt" | sort
n_ckpt=$(find "$ROUND_DIR/checkpoints" -name "year*.pt" ! -name "*.resume.pt" ! -name "*.smoke.pt" | wc -l)
echo "checkpoint: $n_ckpt / 24 (3 seed × 8 年)"
n_resume=$(find "$ROUND_DIR/checkpoints" -name "*.resume.pt" | wc -l)
[ "$n_resume" -eq 0 ] || echo "⚠️ 仍有 $n_resume 个 .resume.pt —— 说明有年份未跑完, 重跑本脚本会续训"

if [ "$n_ckpt" -eq 24 ] && [ "$fail" -eq 0 ]; then
    echo "=== 推理 2020-2026 (formal) ==="
    for seed in "${SEEDS[@]}"; do
        "$PY" train.py infer --seed "$seed" --device cuda \
            > "$LOG_DIR/infer_seed${seed}.log" 2>&1 &
    done
    wait
    echo "=== 跨 seed 聚合 ==="
    "$PY" train.py aggregate
    echo "✅ 全部完成"
else
    echo "⚠️ 年链未跑满 ($n_ckpt/24, fail=$fail), 跳过推理与聚合; 重跑本脚本可续训"
    exit 1
fi
