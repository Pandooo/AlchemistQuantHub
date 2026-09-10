# us_rnn_research r1 baseline — Featurize 部署 runbook

> 研究员手写资产 (非 `pack.py` 产物, 见 featurize SKILL §5.3.1 所有权划分)。
> SPEC 0.1.4 · 变体 `us_rnn_weekly_r1_ohlcv_ohlc4_logcap` · 用户 2026-09-07 授权范围 = **只跑 baseline**。

## 训练什么

一个集合: `λ=1.0` 七通道 baseline, 3 seed × 8 年年链 (2019 cold-start pre-roll → 2020-2026 warm-start)。
**不含** SPEC.8 A8 的 λ 扫描与 A9 的六通道对照 —— 那两项待 baseline 出结果后另行授权。

## ★ 与 abcm 上云的关键差异: 不传 matrix

`pack.py analyze` 报载荷集 **9 个 matrix / 8,208 MB**, 但**本轮一个都不用传**:

- pack (`rounds/r1/cache/pack_*.pt`, 2.11 GB) **已在本地建好并过完 A1 硬门**, 它自带
  fields / close_adj / 标签 / 掩码 / scaler —— 训练与推理只消费 pack。
- `train.py` 只 `import feature` 后调 `load_pack()`; `feature.load_wide()` 里的
  `MatrixAdapter` 是**函数内 import**, 不建 pack 就不会被触发。
- `pack.py` 把 matrix 判进载荷集是因为 AST 扫到了 `feature.py` 的 matrix 名字符串常量
  (那是 `build_pack` 路径用的), 属于**保守判定**, 不是本轮的真实需求。

净效果: 上传量 8.2 GB → **2.11 GB**。按 featurize 单流实测 4.9 MB/s 约 **7 分钟**。

> 若日后要在远端重建 pack (例如换 universe), 才需要传那 9 个 matrix + abcm r3 源 pack。

## 离线准备 (已完成, 不计费)

| 步骤 | 状态 |
|---|---|
| 代码打包 `pack.py pack us_rnn_research` | ✅ `code.tar.gz` 0.5 MB / 254 文件 |
| GPU 并行计划 | ✅ 3 seed 同卡, 估算每进程 1,447 MB, 显存利用 13.2% (RTX 5090 32 GB) |
| 本地链路验证 | ✅ `verify-pack` PASS (含两路采样 max_diff=0) · `train selftest` PASS · 训练 smoke PASS |

## 在线执行 (开机后)

### 0. 更新 SSH 连接信息

`config/auto_compute.yaml#featurize.remotes` 里的 host/port/password 是**历史实例**的,
每次开机都会变。开机后从 Featurize 控制台「打开工作区 ▾ → SSH 连接」弹窗取新值, 更新对应别名。

### 1. 部署代码

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py deploy \
    --target us_rnn_research --remote <alias>
```

**跳过 `sync.py data`** —— 见上方"不传 matrix"。

### 2. 传数据 — ★ 走通道嫁接, **不要**直传 2.11 GB pack

**实测教训 (2026-09-07)**: 直传完整 pack 时本地上行首测只有 **0.13 MB/s**, 2,158 MB 要
**277 分钟** —— GPU 全程空转, 按 ¥3/h 白烧约 ¥14。而云盘上**本来就有 abcm r3 weekly 源 pack**
(前 6 通道 / 标签 / 掩码 / 前 6 维 scaler 全在), 真正缺的只有第 7 通道。

**实际做法**: 只传第 7 通道 + 全量 scaler, 远端拼装。

```bash
# ① 本地导出通道文件 (build-pack 之后; 约 179 MB, gzip 到 78 MB)
#    注意: 不要把 y_raw_short 放进去 —— 远端可从源 pack 的 close_adj 现算, 省 145 MB
# ② 传 (实测 48 秒 / 1.75 MB/s)
REMOTE_CACHE=/home/featurize/work/aqh/code/factor/panyue/us_rnn_research/rounds/r1/cache
rsync -av --partial --inplace -e "ssh -p <port>" \
    factor/panyue/us_rnn_research/rounds/r1/cache/graft_us_rnn_weekly_r1_ohlcv_ohlc4_logcap.pt.gz \
    <remote>:$REMOTE_CACHE/

# ③ 远端解压 + 拼装 (feature.py graft)
ssh <remote> "cd .../exploration && gunzip -kf $REMOTE_CACHE/graft_*.gz && \
    /home/featurize/work/aqh/envs/aqh-5090/bin/python3 feature.py graft --graft $REMOTE_CACHE/graft_*.pt"

# ④ 远端复检 (与本地逐位等价)
ssh <remote> ".../python3 feature.py verify-pack"
```

**等价性**: 前 6 通道来自同一个源 pack、逐字继承; 第 7 通道与全量 scaler 是本地算好原样带过来的。
`graft` 内部校验 dates / symbols / scaler[:6] 与源 pack 一致后才写盘, 且校验源 pack 的
`code_sha256` 与本地建通道文件时用的是同一份。远端 `verify-pack` 实测全 PASS,
含「两路采样一致 max_diff=0」。

**净效果**: 2,158 MB → 78 MB, 277 分钟 → 48 秒。

> 同账号多实例共享 `/home/featurize/work` (同一 NFS, SKILL §3.6), 所以拼好的 pack
> **后续实例开机即用**。第二次上云前先 `ls -la $REMOTE_CACHE` 确认, 别白传。

> **什么时候才需要直传 / 重建**: 换 universe、换特征几何、换标签窗 —— 那时源 pack 本身失效,
> 需要传 9 个 matrix (8.2 GB) 在远端跑完整 `build-pack`。只加/改通道时一律走 graft。

### 3. 环境 — ★ 5090 必须用 `envs/aqh-5090`

**不要跑 `sync.py setup` 装 torch** —— 云盘上已有可用环境, 但**只有一个能在 5090 上跑**:

| 环境 | torch | arch list | `is_available()` | 实跑 kernel |
|---|---|---|---|---|
| 系统 `/environment/miniconda3/bin/python` | 2.2.2+cu121 | …sm_90 | **True** | ❌ `no kernel image` |
| `envs/aqh-system-site` | 2.5.1+cu121 | …sm_90 | **True** | ❌ |
| **`envs/aqh-5090`** | **2.8.0+cu128** | sm_100/**sm_120** | True | ✅ 实测 matmul 通过 |

RTX 5090 是 Blackwell (sm_120)。★ **`torch.cuda.is_available()` 返回 True 与能否执行 kernel 无关** ——
只看它会把系统 Python 判成可用, 然后在训练第一个 batch 才炸。`run_r1_featurize.sh` 的前置检查
已把"实跑一次 `x @ x`"做成硬门。完整说明见 featurize SKILL §6.0.1。

实测远端 `envs/aqh-5090` 依赖齐备: numpy 1.26.4 / pandas 2.2.2 / pyarrow 24.0.0, MPS 二进制在位。

### 4. 训练 (3 seed 并行, 含 MPS)

```bash
ssh <remote> "cd /home/featurize/work/aqh/code/factor/panyue/us_rnn_research/cloud_deploy && \
    nohup bash run_r1_featurize.sh > run_r1.log 2>&1 &"
```

脚本自身会: 校验 pack → 起 MPS → 跑 selftest → 3 seed 并行年链 → 清点 24 个 checkpoint
→ 推理 2020-2026 → 跨 seed 聚合。

**吞吐必须实测确认** (SKILL §3.5 唯一可信口径): 看日志里单 ep 的墙钟耗时,
`吞吐 = 并发数 / 单ep耗时` 应显著高于单进程。`pgrep -af nvidia-cuda-mps-server`
**有输出**才算 MPS 真的生效 —— 只有 `-control` 守护没有 `-server` 等于没开。

### 5. 回收

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py collect --target us_rnn_research
```

## 预期规模

| 项 | 值 |
|---|---|
| checkpoint | 24 个 (3 seed × 8 年) + 每 seed 每年一份 `epoch_metrics_*.json` |
| serving score | 3 seed × 7 年 (2020-2026) parquet + 1 份 formal 聚合 |
| epoch 数 | 冷启动年 (2019) 约 58 ep (min_epochs 10 + patience 20, best 通常在 30-40); 热启动年约 30 ep |
| 墙钟估计 | 5-7 小时 (按 abcm 5090 3 并发 MPS 68.7 s/ep 折算; 本模型无 ASTGNN 的 N×N 图交互, 应更快) |

## 释放前检查 (不可逆)

平台原话: **"退还之后该服务器中除 Work 目录之外的文件都会立即销毁"**。释放前确认:

1. `find $ROUND_DIR/checkpoints -name "year*.pt" ! -name "*.resume.pt" | wc -l` == 24
2. serving score parquet 与 formal 聚合都在 `/home/featurize/work` 下
3. `sync.py collect` 已成功拉回本地, 或明确记录"同 workspace 重开后先 collect, 不重训"
4. 控制台点退还前, 校验实例 ID 计数 == 1, 点后须见"未找到实例"

## 中断恢复 (P14)

任何中断 (断线 / 抢占 / 手动 kill) 后, **重跑同一条 `run_r1_featurize.sh` 即可** ——
每个 epoch 末原子写的 `.resume.pt` 带 model + optimizer + 早停状态 + RNG,
重启自动从断点续训 (优先于 warm-start), 不会从 ep1 重来。

判断是否还有未完成年份: `find $ROUND_DIR/checkpoints -name "*.resume.pt"` 非空即有。
