#!/usr/bin/env bash
# us_abcm_research r5「风格增强」— Featurize 远端入口 (研究员手写资产, 非 pack.py 产物)
#
# SPEC 0.6.0: d_in 6 -> 14 (追加 8 个量价派生风格通道), weekly only, **单 seed 990203**,
# 与 r4 同 seed 构成受控对照。universe / 标签 / 损失 / 编码器 / 超参 / 费率全部沿用 r4。
#
# 调度: 单 seed, 年链在进程内串行 (2020-2026 每年 warm-start 自同 seed 上一年)。
#   ★ 因此**无并行维度**, 不开 CUDA MPS —— MPS 只对同卡多进程有意义 (SKILL §3.5)。
#   gpu_parallel_plan 实测 parallel_tasks=1, 显存占用约 12.6% (估), 单进程即算力饱和。
#
# ★ 本脚本必须一路跑到 infer 结束, 不能只训练。SKILL §6.6 记载过一次真实损失:
#   40 个 checkpoint 训完即释放实例, 收尾清单漏了 "跑 infer 产 serving",
#   事后要做分组回测才发现 serving 从未产出 —— 而那时 pack 与 GPU 都已随实例销毁。
#
# P14: 中断后重跑同一命令即自动从 .resume.pt 续训, 不会从 ep1 重来。
#      build-pack / 已完成年份 / 已存在 serving 均会被校验后跳过, 重跑是幂等的。
set -euo pipefail

REMOTE_BASE="${REMOTE_BASE:-/home/featurize/work/aqh}"
CODE_DIR="$REMOTE_BASE/code"
RESEARCH="$CODE_DIR/factor/panyue/us_abcm_research"
EXPLORE="$RESEARCH/exploration"
ROUND_DIR="$RESEARCH/rounds/r5"
LOG_DIR="$ROUND_DIR/logs"
PACK="$ROUND_DIR/cache/pack_us_abcm_weekly_r5_style14_liq1m.pt"
SEED=990203

# ★ 必须用 aqh-5090 环境: RTX 5090 是 Blackwell (sm_120), 而系统 python (torch 2.2.2+cu121)
# 与 envs/aqh-system-site (2.5.1+cu121) 的 arch list 都只到 sm_90。
# `torch.cuda.is_available()` 在这两个环境上**返回 True 却跑不了 kernel** (SKILL §6.0.1),
# 会一路骗到第一个 batch 才炸。故下方前置检查必须实测一次 matmul。
PY="${PY:-$REMOTE_BASE/envs/aqh-5090/bin/python3}"

mkdir -p "$LOG_DIR" "$ROUND_DIR/cache"
cd "$EXPLORE"

echo "════════════════════════════════════════════════════════════"
echo " us_abcm r5 style14 | weekly | seed $SEED | SPEC 0.6.0"
echo "════════════════════════════════════════════════════════════"

echo "=== [1/6] 前置检查: GPU kernel 实测 ==="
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
x = torch.randn(4096, 4096, device="cuda")
print("kernel 实测 OK:", round(float((x @ x).sum()), 2))
PYCHK
nvidia-smi --query-gpu=name,memory.total,memory.used --format=csv,noheader
free -g | head -2

echo "=== [2/6] selftest (含 G2 两路采样一致性回归, 秒级) ==="
# G2 判据 max_diff = 0 —— 这是 SPEC ⑭ 缺陷的检出方式, 失败即停, 不得放宽阈值。
PYTHONPATH="$CODE_DIR" "$PY" train_r1.py selftest --path weekly --round r5

echo "=== [3/6] data-preflight ==="
PYTHONPATH="$CODE_DIR" "$PY" train_r1.py data-preflight --path weekly --round r5

echo "=== [4/6] build-pack (14 通道全量) ==="
if [ -f "$PACK" ]; then
    echo "pack 已存在, 跳过构建: $(du -h "$PACK" | cut -f1)"
else
    # 风格通道用 pandas rolling 在 (5199, 7335) float64 上算 cov/std, 峰值内存较高;
    # 若 OOM, 先看 free -g, 不要靠缩小 universe 绕过 (那会改变 SPEC 的域定义)。
    echo "开始构建 (含 8 风格通道 + KNN240 + 三遍流式 scaler, 预计 30-60 min)..."
    PYTHONPATH="$CODE_DIR" "$PY" train_r1.py build-pack \
        --path weekly --round r5 2>&1 | tee "$LOG_DIR/build_pack_r5.log"
fi
echo "=== verify-pack ==="
PYTHONPATH="$CODE_DIR" "$PY" train_r1.py verify-pack --path weekly --round r5 \
    | tee "$LOG_DIR/verify_pack_r5.json"

echo "=== [5/6] 训练年链 2019 pre-roll -> 2020-2026 (单 seed, 串行) ==="
# max-parallel 1: 年链 warm-start 串行, 无并行维度。
PYTHONPATH="$CODE_DIR" "$PY" train_r1.py dag \
    --path weekly --round r5 \
    --years 2019-2026 --seeds "$SEED" --max-parallel 1 \
    2>&1 | tee -a "$LOG_DIR/train_r5_seed${SEED}.log"

echo "=== checkpoint 清点 ==="
find "$ROUND_DIR/checkpoints" -name "seed_${SEED}.pt" | sort
CKPT_N=$(find "$ROUND_DIR/checkpoints" -name "seed_${SEED}.pt" | wc -l)
echo "checkpoint 数: $CKPT_N (期望 8: 2019-2026)"
[ "$CKPT_N" -eq 8 ] || { echo "❌ checkpoint 不足 8, 停在此处不做推理"; exit 1; }

echo "=== [6/6] ★ 推理出分 2020-2026 (释放实例前必须完成) ==="
# SKILL §6.6: 训练编排 (dag) **不包含推理**。serving/score 是独立命令。
# 漏跑这一步 = 拿不到任何可评价的分数, 而实例一释放 pack 就没了。
PYTHONPATH="$CODE_DIR" "$PY" train_r1.py infer \
    --path weekly --round r5 --years 2020-2026 \
    2>&1 | tee -a "$LOG_DIR/infer_r5_seed${SEED}.log"

echo "=== 产物清点 ==="
find "$ROUND_DIR/results" -name "*.parquet" | head -30
echo "serving 文件数: $(find "$ROUND_DIR/results" -name '*.parquet' | wc -l)"
echo "pack: $(du -h "$PACK" | cut -f1)  (★ 释放实例前务必回传 —— pack_sha256 跨架构不可复现, 见 SKILL §6.6)"

echo "════════════════════════════════════════════════════════════"
echo " r5 远端流程完成。回收顺序: collect 产物 -> 校验完整 -> 再退还实例"
echo "════════════════════════════════════════════════════════════"
