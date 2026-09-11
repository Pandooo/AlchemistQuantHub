#!/usr/bin/env bash
# us_abcm_research r6「标签改造」— Featurize 远端入口 (研究员手写资产, 非 pack.py 产物)
#
# SPEC 0.8.0 (⑰): 基线回到 r3 (6 通道纯量价 + identity_support 全域), 差异**只在标签**:
#   baseline = r3 原口径 (干净对照, 排除 ⑭ 修复带来的混淆)
#   A = fwd 对 log(市值) OLS 残差          (两标签都改)
#   B = fwd10 / 过去60日已实现波动率        (只改 MSE 项)
#   C = fwd 对 过去60日已实现波动率 残差    (两标签都改)
#   D = fwd10 / 未来同期已实现波动率        (只改 MSE 项)
#   E = fwd 对 未来同期已实现波动率 残差    (两标签都改)
#
# ★ 五(六)个变体**共用一个 pack** —— 特征完全相同, 只有标签不同。pack 内含全部标签集,
#   训练时由 --label-variant 选用。同账号多实例共享 /home/featurize/work NFS,
#   故**卡 B 直接读卡 A 建好的 pack, 零重建零重传** (featurize SKILL §3.6)。
#
# ★ 用法 (两张卡各跑一次, ROLE 不同):
#     ROLE=A bash run_r6_labels_featurize.sh    # 卡 A: 建 pack + 训 baseline/A/B
#     ROLE=B bash run_r6_labels_featurize.sh    # 卡 B: 等 pack 就绪 + 训 C/D/E
#   按卡分配的训练单元互不相交 —— 跨 NFS 主机的 flock 不可靠, 不能靠它防重复 (SKILL §3.6)。
#
# ★ 同卡多进程**必须开 CUDA MPS**: 不开时是时间片轮转, 3 并发吞吐 0.91× (等于零增益);
#   开后 1.615× (SKILL §3.5 实测)。
#
# P14: 中断后重跑同一命令即自动从 .resume.pt 续训; 已完成年份与已存在 serving 会被校验后跳过。
set -euo pipefail

ROLE="${ROLE:?必须指定 ROLE=A 或 ROLE=B}"
REMOTE_BASE="${REMOTE_BASE:-/home/featurize/work/aqh}"
CODE_DIR="$REMOTE_BASE/code"
RESEARCH="$CODE_DIR/factor/panyue/us_abcm_research"
EXPLORE="$RESEARCH/exploration"
ROUND_DIR="$RESEARCH/rounds/r6"
LOG_DIR="$ROUND_DIR/logs"
PACK="$ROUND_DIR/cache/pack_us_abcm_weekly_r6_label_shared.pt"
SEED=990203
YEARS="2019-2025"          # 2019 冷启动 pre-roll + 2020-2025 正式年 (用户 2026-09-08: 不训 2026)
INFER_YEARS="2020-2025"

# 用户 2026-09-08 裁定: **不训 baseline** —— r3 已有 seed 990203 完整结果, 而 ⑭ 缺陷
# 对 RankIC 的影响仅 0.1658 vs 0.1639 (约 0.002), 不值得单独占一个变体的算力。对照用 r3。
# ★★ 单卡最多 3 个变体 —— 显存硬约束 (2026-09-08 实测):
#   每变体约 7 GB (pack 常驻 GPU + GRU 激活), RTX 5090 共 31.4 GB。
#   实测 4 并发 = 29 GB 只剩 500 MB, 第 5 个直接
#   `torch.OutOfMemoryError: Tried to allocate 1.47 GiB`; 3 并发 = 21.7 GB 余量 9.7 GB 安全。
#   故五个变体必须分两张卡: 卡 A 跑 A/B/C, 卡 B 跑 D/E (即用户 2026-09-08 的原始分配)。
case "$ROLE" in
    A)  VARIANTS=(A B C); BUILD_PACK=1 ;;   # 卡 A: 建共享 pack + 训 A/B/C
    B)  VARIANTS=(D E);   BUILD_PACK=0 ;;   # 卡 B: 读卡 A 的共享 pack + 训 D/E
    *) echo "❌ ROLE 必须是 A 或 B"; exit 1 ;;
esac

# ★ RTX 5090 是 Blackwell (sm_120); 系统 python 与 aqh-system-site 的 torch arch list 只到
# sm_90, 且 `torch.cuda.is_available()` 会返回 True 却跑不了 kernel (SKILL §6.0.1)。
PY="${PY:-$REMOTE_BASE/envs/aqh-5090/bin/python3}"

mkdir -p "$LOG_DIR" "$ROUND_DIR/cache"
cd "$EXPLORE"

echo "════════════════════════════════════════════════════════════"
echo " us_abcm r6 标签改造 | ROLE=$ROLE | 变体: ${VARIANTS[*]} | seed $SEED"
echo " 模型年 $YEARS (2019 冷启动) | SPEC 0.8.0"
echo "════════════════════════════════════════════════════════════"

echo "=== [1/5] GPU kernel 实测 (不能只看 is_available) ==="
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

echo "=== [2/5] selftest (含 G2 两路采样一致 + d_in==6 硬门) ==="
PYTHONPATH="$CODE_DIR" "$PY" train_r6.py selftest --path weekly --round r6

# ★ 磁盘预检 (2026-09-08 教训): 云盘 100G 曾只剩 15G, 而 pack 原子写需要
# 「临时文件 + 最终文件」两份空间 —— 结果写到 3.86 GiB 被截断, torch.load 报
# "failed finding central directory", 两张卡同时空转计费。故写 pack 前先验空间。
FREE_GB=$(df -BG --output=avail /home/featurize/work | tail -1 | tr -dc '0-9')
NEED_GB=14   # r6 pack 约 6 GB, 原子写峰值 2x, 再留 2 GB 余量
echo "云盘可用 ${FREE_GB} GB (需 ≥ ${NEED_GB} GB)"
if [ "${FREE_GB:-0}" -lt "$NEED_GB" ]; then
    echo "❌ 云盘空间不足: 可用 ${FREE_GB} GB < 需要 ${NEED_GB} GB"
    echo "   清理建议: 旧 round 的 pack 可删 (本地已有 checkpoint/score, pack 可重建)"
    echo "   find /home/featurize/work/aqh -name 'pack_*.pt' -exec du -h {} \\;"
    exit 1
fi

echo "=== [3/5] pack (五变体共用) ==="
if [ "$BUILD_PACK" = "1" ]; then
    if [ -f "$PACK" ]; then
        echo "pack 已存在, 跳过: $(du -h "$PACK" | cut -f1)"
    else
        PYTHONPATH="$CODE_DIR" "$PY" train_r6.py data-preflight --path weekly --round r6
        echo "构建共享 pack (6 通道 + 全域 + 六套标签, 预计 20-40 min)..."
        PYTHONPATH="$CODE_DIR" "$PY" train_r6.py build-pack --path weekly --round r6 \
            2>&1 | tee "$LOG_DIR/build_pack_r6.log"
    fi
    PYTHONPATH="$CODE_DIR" "$PY" train_r6.py verify-pack --path weekly --round r6 \
        | tee "$LOG_DIR/verify_pack_r6.json"
else
    # 卡 B: 等卡 A 把共享 pack 建好 (NFS 共享盘, 最多等 90 min)
    echo "卡 B 等待卡 A 的共享 pack..."
    for i in $(seq 1 180); do
        [ -f "$PACK" ] && { sleep 30; break; }   # 多等 30s 确保原子写完成
        sleep 30
    done
    [ -f "$PACK" ] || { echo "❌ 等待共享 pack 超时 (90 min)"; exit 1; }
    echo "共享 pack 就绪: $(du -h "$PACK" | cut -f1)"
    PYTHONPATH="$CODE_DIR" "$PY" train_r6.py verify-pack --path weekly --round r6 >/dev/null
fi

echo "=== [4/5] 启用 CUDA MPS (同卡多进程的前提) ==="
export CUDA_MPS_PIPE_DIRECTORY=/tmp/nvidia-mps
export CUDA_MPS_LOG_DIRECTORY=/tmp/nvidia-mps-log
mkdir -p "$CUDA_MPS_PIPE_DIRECTORY" "$CUDA_MPS_LOG_DIRECTORY"
pgrep -f nvidia-cuda-mps-control >/dev/null || nvidia-cuda-mps-control -d
sleep 2
pgrep -af nvidia-cuda-mps-control || { echo "❌ MPS control 未启动"; exit 1; }
echo "★ MPS control 已起; 训练进程连上后 pgrep -af nvidia-cuda-mps-server 才有输出"

echo "=== [5/5] 并行训练 ${#VARIANTS[@]} 个标签变体 ($YEARS) ==="
pids=()
for v in "${VARIANTS[@]}"; do
    echo "  启动变体 $v"
    PYTHONPATH="$CODE_DIR" nohup "$PY" train_r6.py dag \
        --path weekly --round r6 --label-variant "$v" \
        --years "$YEARS" --seeds "$SEED" --max-parallel 1 \
        > "$LOG_DIR/train_r6_${v}.log" 2>&1 &
    pids+=($!)
    sleep 5
done
echo "已启动 ${#pids[@]} 个训练进程: ${pids[*]}"
fail=0
for pid in "${pids[@]}"; do wait "$pid" || fail=1; done
[ "$fail" = "0" ] || { echo "❌ 有训练进程失败, 停在推理前"; exit 1; }

echo "=== checkpoint 清点 ==="
for v in "${VARIANTS[@]}"; do
    n=$(find "$ROUND_DIR/checkpoints/stage1/us_abcm_weekly_r6_label_${v}" \
        -name "seed_${SEED}.pt" 2>/dev/null | wc -l)
    echo "  $v: $n / 7 (2019-2025)"
    [ "$n" -eq 7 ] || { echo "❌ 变体 $v checkpoint 不足 7, 停在推理前"; exit 1; }
    # 变体隔离自检: 确认没有串到别的变体目录 (2026-09-08 曾因 dag 漏传 --label-variant
    # 而全部写进 baseline 目录并互相抢 owner.lock)
    grep -q -- "--label-variant ${v}" "$LOG_DIR/train_r6_${v}.log" 2>/dev/null \
        || echo "  ⚠️ $v 的 dag 日志未见 --label-variant, 请核对隔离"
done

echo "=== ★ 推理出分 $INFER_YEARS (释放实例前必须完成) ==="
# SKILL §6.6: dag 不含推理; 漏跑这步 = 拿不到任何可评价的分数, 而实例一释放 pack 就没了。
for v in "${VARIANTS[@]}"; do
    echo "  推理变体 $v"
    PYTHONPATH="$CODE_DIR" "$PY" train_r6.py infer \
        --path weekly --round r6 --label-variant "$v" --years "$INFER_YEARS" \
        2>&1 | tee -a "$LOG_DIR/infer_r6_${v}.log"
done

echo "=== 产物清点 ==="
for v in "${VARIANTS[@]}"; do
    n=$(find "$ROUND_DIR/results/stage1_serving/us_abcm_weekly_r6_label_${v}" \
        -name "*_score.parquet" 2>/dev/null | wc -l)
    echo "  $v serving: $n / 6 (2020-2025)"
done
echo "pack: $(du -h "$PACK" | cut -f1)"

echo "════════════════════════════════════════════════════════════"
echo " ROLE=$ROLE 完成。回收顺序: collect 产物 -> 校验完整 -> 再退还实例"
echo "════════════════════════════════════════════════════════════"
