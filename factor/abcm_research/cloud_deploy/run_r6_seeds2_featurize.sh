#!/usr/bin/env bash
# abcm_research r5「监督式风险剥离」— Featurize 远端入口 (研究员手写资产, 非 pack.py 产物)
#
# SPEC 1.8.0 §3.3B: 骨架逐位继承 R3 weekly (16α+16risk), 差异在标签的剥离维与顺序:
#   设计阵 = [1 | 质量(PB-ROE) | 红利(股息率)]  —— 仅 3 列, **不含行业**
#   顺序   = 秩空间回归 (先 rank_cdf 再取残差), 与 r5 相反
#   保留   = 成长/市值/动量/波动/流动性/beta/杠杆/非线性市值 全部不剥
# 目的: r5 全剥十风格+行业伤了模型 (IC 0.135→0.118); r6 只剥与成长对立的质量与红利,
#       让因子自然向成长倾斜, 同时保住量价传导路径。
#
# ★ 本脚本 = r6 补训第 2/3 个 seed (3407, 1729), 与已完成的 990203 凑成 3 seed 集成。
#   **双卡各一条 seed 年链**, 不开 CUDA MPS: cmd_dag 显式禁止 max_parallel > len(gpu_ids)
#   ("禁止同卡静默超卖"), 而按卡时计费下「双卡 6.5h」与「单卡串行 13h」总价相同,
#   双卡省一半墙钟。seed 内年份仍严格串行 (跨年 warm-start 有依赖)。
#
# ★ 两条链的 (seed) 所有权互斥, 各写各的 seed_<S>.pt, 不存在 checkpoint 争用。
#   pack 只读共享, 两进程同时 mmap 同一文件安全。
#
# ★ pack 必须自建: 标签口径与 R3 不同, 且训练器新增中性化逻辑使 code_sha256 改变,
#   R3/R4 的 pack 与 checkpoint 身份校验一律不再匹配 (SPEC §3.6 r5 覆盖段)。
#
# ★ 首跑铁律 (SKILL §3.6): 这是全新代码路径 (build-pack 改动 + code_sha256 变更 +
#   新 round), 只租一张卡; 确认 build-pack 落盘通过 readback 且训练完成 ≥1 个 epoch
#   之后, 才谈横向扩容。
#
# P14: 中断后重跑同一命令即自动从 .resume.pt 续训; 已完成年份与已存在 serving 会被
#      校验后跳过, 故本脚本可安全重复执行。
set -euo pipefail

REMOTE_BASE="${REMOTE_BASE:-/home/featurize/work/aqh}"
CODE_DIR="$REMOTE_BASE/code"
RESEARCH="$CODE_DIR/factor/panyue/abcm_research"
EXPLORE="$RESEARCH/exploration"
ROUND_DIR="$RESEARCH/rounds/r6"
LOG_DIR="$ROUND_DIR/logs"
VARIANT="weekly_r6_growth_tilt"
PACK="$ROUND_DIR/cache/pack_${VARIANT}.pt"
SEEDS="${SEEDS:-3407,1729}"   # 990203 已完成, 本轮补另外两个
YEARS="2017-2026"          # 2017 冷启动 pre-roll
INFER_YEARS="2018-2026"    # 正式发布边界 (SPEC r5_formal_years)
NEED_GB=8                  # 双链 checkpoint 并发写, 余量再放宽                  # weekly pack 约 1.2 GB, 原子写峰值 2x, 余量从宽

# RTX 4090 是 Ada (sm_89)。系统 python 的 torch arch list 通常到 sm_90 已覆盖,
# 但 `is_available()` 会骗人 (SKILL §6.0.1), 故下面 [1/6] 一律实测 kernel。
# envs/aqh-5090 (torch 2.8.0+cu128) 在 4090 上也已验证可用 (SKILL §3.6)。
PY="${PY:-}"
if [ -z "$PY" ]; then
    for cand in "$REMOTE_BASE/envs/aqh-5090/bin/python3" \
                "$REMOTE_BASE/envs/aqh-system-site/bin/python" \
                /environment/miniconda3/bin/python; do
        [ -x "$cand" ] && { PY="$cand"; break; }
    done
fi
[ -n "$PY" ] || { echo "❌ 找不到可用 python 解释器"; exit 1; }

mkdir -p "$LOG_DIR" "$ROUND_DIR/cache"
cd "$EXPLORE"

echo "════════════════════════════════════════════════════════════"
echo " abcm_research r6 成长倾斜 补训 | seeds $SEEDS | 双卡双链 (990203 已完成)"
echo " 变体 $VARIANT | 模型年 $YEARS (2017 冷启) | 正式 $INFER_YEARS"
echo " 解释器 $PY"
echo "════════════════════════════════════════════════════════════"

echo "=== [1/6] GPU kernel 实测 (不能只看 is_available) ==="
"$PY" - <<'PYCHK'
import sys, torch
print("torch", torch.__version__, "| arch list:", torch.cuda.get_arch_list())
if not torch.cuda.is_available():
    sys.exit("❌ CUDA 不可用")
cap = torch.cuda.get_device_capability(0)
arch = f"sm_{cap[0]}{cap[1]}"
print("设备:", torch.cuda.get_device_name(0), "|", arch)
# ★ 判据是 kernel 能不能真跑, 不是 arch list 字面包含。RTX 4090 (sm_89) 在
# torch 2.8.0+cu128 下 arch list 无 sm_89, 但靠同族 sm_86 cubin 二进制兼容,
# 实测 matmul 正常 (2026-09-08 实测; featurize SKILL §3.6 亦记载)。
# 用字面包含做硬门会误杀 4090 —— 故这里只提示, 由下面的真实 kernel 执行定生死。
if arch not in torch.cuda.get_arch_list():
    print(f"⚠️ arch list 未列 {arch}, 依赖同族 cubin 兼容 —— 以下 kernel 实测为准")
try:
    x = torch.randn(4096, 4096, device="cuda")
    print("kernel 实测 OK:", round(float((x @ x).sum()), 2))
except RuntimeError as exc:
    sys.exit(f"❌ {arch} kernel 实测失败: {exc} —— 换一个匹配该架构的 torch 环境")
PYCHK
nvidia-smi --query-gpu=name,memory.total,memory.used --format=csv,noheader
free -g | head -2

echo "=== [2/6] 云盘空间硬门 (原子写需要两份空间) ==="
# 2026-09-08 教训: 云盘 100G 共享, 曾只剩 15G, pack 写到 3.86 GiB 被**静默截断**,
# 只有 readback 才暴露 "failed finding central directory", 期间两张卡一起空转计费。
FREE_GB=$(df -BG --output=avail /home/featurize/work | tail -1 | tr -dc '0-9')
echo "云盘可用 ${FREE_GB} GB (需 ≥ ${NEED_GB} GB)"
if [ "${FREE_GB:-0}" -lt "$NEED_GB" ]; then
    echo "❌ 云盘空间不足: ${FREE_GB} GB < ${NEED_GB} GB"
    echo "   可清理: 旧 round 的 pack_*.pt (本地已有 checkpoint/serving 时可安全删)"
    echo "   find /home/featurize/work/aqh -name 'pack_*.pt' -exec du -h {} \\;"
    exit 1
fi

echo "=== [3/6] 数据预检 (8 行情 + 股息率 matrix; PB-ROE 走 factor result) ==="
PYTHONPATH="$CODE_DIR" "$PY" train_r2.py data-preflight --path weekly --round r6 \
    2>&1 | tee "$LOG_DIR/data_preflight_r6.log"

echo "=== [4/6] build-pack (含 CNE5 中性化标签) ==="
if [ -f "$PACK" ]; then
    echo "pack 已存在, 跳过构建: $(du -h "$PACK" | cut -f1)"
else
    echo "构建 pack (KNN240 + pre-2017 scaler + CNE5 中性化, 预计 30-60 min)..."
    PYTHONPATH="$CODE_DIR" "$PY" train_r2.py build-pack --path weekly --round r6 \
        2>&1 | tee "$LOG_DIR/build_pack_r6.log"
fi
# readback 硬门: 截断的 pack 只有真正读一次才暴露
PYTHONPATH="$CODE_DIR" "$PY" train_r2.py verify-pack --path weekly --round r6 \
    | tee "$LOG_DIR/verify_pack_r6.json"
echo "pack 就绪: $(du -h "$PACK" | cut -f1)"
grep -E "PB-ROE|股息率|训练准入|标签中性化" "$LOG_DIR/build_pack_r6.log" 2>/dev/null || true

echo "=== [5/6] 训练年链 $YEARS (单 seed 串行, warm-start 逐年承接) ==="
PYTHONPATH="$CODE_DIR" "$PY" train_r2.py dag \
    --path weekly --round r6 \
    --years "$YEARS" --seeds "$SEEDS" \
    --max-parallel 2 --gpu-ids 0,1 \
    2>&1 | tee "$LOG_DIR/train_r6_seeds2.log"

fail_ck=0
for S in ${SEEDS//,/ }; do
    n_ckpt=$(find "$ROUND_DIR/checkpoints/stage1/$VARIANT" -name "seed_${S}.pt" 2>/dev/null | wc -l)
    echo "checkpoint seed=$S: $n_ckpt / 10 (2017-2026)"
    [ "$n_ckpt" -eq 10 ] || fail_ck=1
done
[ "$fail_ck" -eq 0 ] || { echo "❌ 有 seed 的 checkpoint 不足 10, 停在推理前"; exit 1; }
n_resume=$(find "$ROUND_DIR/checkpoints/stage1/$VARIANT" -name "*.resume.pt" 2>/dev/null | wc -l)
[ "$n_resume" -eq 0 ] || echo "⚠️ 仍有 $n_resume 个 .resume.pt, 说明有年份未正常收尾"

echo "=== [6/6] ★ 推理出分 $INFER_YEARS (释放实例前必须完成) ==="
# SKILL §6.6: dag **不含**推理; 漏跑这步 = 没有任何可评价的分数, 而实例一释放 pack 就没了。
PYTHONPATH="$CODE_DIR" "$PY" train_r2.py infer \
    --path weekly --round r6 --years "$INFER_YEARS" --seeds "$SEEDS" \
    2>&1 | tee "$LOG_DIR/infer_r6_seeds2.log"

n_serving=$(find "$ROUND_DIR/results/stage1_serving/$VARIANT" -name "*score*.parquet" 2>/dev/null | wc -l)
n_weak=$(find "$ROUND_DIR/results/stage1_serving/$VARIANT" -name "*weak*" 2>/dev/null | wc -l)
echo "serving score: $n_serving / 18 (2 seed × 2018-2026) | weak: $n_weak"

echo "════════════════════════════════════════════════════════════"
echo " r6 完成。回收顺序 (SKILL §6.6): collect 产物 → 逐字节校验 → 再退还实例"
echo " 必须回收: checkpoints/ results/ logs/ (pack 本地已有同一份, 无需再拉)"
echo " (pack_sha256 跨架构不可复现, 本地重建的 pack 不能用于事后推理)"
echo "════════════════════════════════════════════════════════════"
