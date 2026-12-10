---
name: featurize
description: 云GPU计算工具 (Featurize 平台)。将因子/策略代码+数据打包、同步到 Featurize 云平台、远程执行、回收结果。触发词：/auto-compute:featurize、云计算、GPU训练
argument-hint: "[name] [--ssh \"ssh命令\"]"
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 ──
phase: forward
depends-on:
  - "factor/construct + factor/backtest 已就绪 (target=factor 时)"
  - "strategy/construct + strategy/backtest 已就绪 (target=strategy 时)"
  - "config/auto_compute.yaml#featurize 存在 (api_token / dataset_uuid / ssh)"
  - "Featurize 平台数据集已预解压 (Web 端手动触发)"
produces:
  - "<target>/cloud_deploy/manifest.json (打包清单 + 依赖分析 + 入口命令)"
  - "<target>/cloud_deploy/code.tar.gz (代码包, <1MB)"
  - "<target>/cloud_deploy/setup.sh + run.sh (远端入口脚本)"
  - "<target>/cloud_deploy/results/ (collect 后回收的远端产物)"
  - "rounds/r{N}/factors/{FACTOR_CODE}/checkpoints/ + status.json + logs/ (训练阶段产物)"
  - "rounds/r{N}/checkpoint_registry.json (模型类因子回迁清单)"
skip-allowed: true
---

# /auto-compute:featurize — 云GPU计算 (Featurize 平台)

> **适用场景**: 因子/策略训练需要 GPU 加速（Transformer、LightGBM-GPU、Optuna 大搜索空间等），本地 CPU 无法在合理时间内完成。
>
> **核心原则: 开机就要能工作**。一切数据准备、数据集上传、预解压验证都必须在开机前完成。开机=计费，开机后只做 deploy→run→collect。

## §1 支持的目标类型

| 类型 | 搜索路径 | 入口脚本 | Runner |
|------|---------|---------|--------|
| factor | `factor/{name}/` | `exploration/factor.py` | `run_factor.py` + `run_backtest.py` |
| strategy | `strategy/{cat}/{name}/` | `exploration/strategy.py` | `run_backtest.py` |

[[agent/skills/compute/featurize/scripts/pack.py|pack.py]] 自动检测目标类型，无需手动指定。

## §2 前置硬门槛 A — GPU 必要性 (不可跳过)

**pack/deploy/run 任何一步之前, 必须验证两条, 任一不满足 → ABORT + 建议本地并行**:

1. **代码里有 GPU 调用**: `grep 'import torch|cupy|tensorflow|jax|mlx'` — 必须存在
2. **瓶颈是 GPU 可加速的**: 纯 numpy/pandas 循环不会因 GPU 变快

快速自检:

```bash
TARGET_DIR="factor/{name}/exploration"   # 或 strategy/<cat>/<name>/exploration
grep -rE "^import (torch|cupy|tensorflow|jax|mlx)|^from (torch|cupy|tensorflow|jax|mlx)" "$TARGET_DIR" | head -3
```

门槛 A FAIL 时建议:

| 方案 | 何时选择 |
|------|---------|
| 本地多进程并行 (`concurrent.futures.ProcessPoolExecutor`) | 单机核多 + 内存够 |
| 云端 CPU 多核实例 (非 GPU) | 本地核数/内存不足 |

## §3 前置硬门槛 B — GPU 并行资源规划 (不可跳过)

**目标**: 上云后优先提升 GPU 计算效率, 避免单模型低显存占用 + 低利用率长时间空跑。任何 GPU 长跑在 `run` 前必须给出并行计划或明确说明不能并行。

### 3.1 标准原则

1. **先并行独立任务, 再考虑改 batch**: seed / mode / factor / 可独立年份模型优先做进程级并行; batch size 若是研报参数或等价于"每个交易日所有股"，不得为了吃显存随意改。
2. **并行维度必须无训练依赖**: 多 seed、不同子因子、年度冷启动模型通常可并行; 若某年度依赖上一年度权重 warm-start, 不可跨年并行。
3. **先 smoke 测单进程峰值显存**: 有实测峰值就用实测; 无实测时才用 `estimate_torch_sequence_vram_mb` 估算, 并以 1 个进程 smoke 校正。
4. **保留安全余量**: 默认 `target_util=0.90`, `reserve=2048 MiB`; 训练过程中若出现 OOM, 先降低 `max_parallel`, 不改研究参数。
5. **输出必须留痕**: 并行计划、实际 GPU watcher、每个进程日志、checkpoint count 和 `checkpoint_registry.json` 都要随结果回收。
6. **★ 同卡多进程必须开 CUDA MPS**: 不开 MPS 时多进程是时间片轮转、各自 kernel 互相排队, 并行**零增益**。2026-09-03 实测 RTX 5090 同一份活: 2 并发 0.92×、3 并发 0.91× (做 N 倍的活、慢 N 倍多一点)。开 MPS 后真正共享 SM: 2 并发 **1.336×**、3 并发 **1.615×**; RTX 4090 独立复现 2 并发 **1.325×**, 说明增益来自机制而非单卡偶然。启用与验证见 §3.5。
7. **★ 显存充足 ≠ 可并行**: §3.2 的计划按显存推 `parallel_tasks`, 那是**必要非充分**条件。实测 us_abcm 训练单进程只占 21% 显存而算力已饱和 —— 瓶颈是算力调度; 无 MPS 时加进程只是交错。拿到计划的 N 之后仍须开 MPS, 并用**单 ep 墙钟耗时**确认吞吐真的涨了。

### 3.2 标准工具

核心计算落在 `quant_core.runtime.gpu_parallel`, skill 侧 wrapper 为 [[agent/skills/compute/featurize/scripts/gpu_parallel_plan.py|gpu_parallel_plan.py]]:

```bash
# 模式 A: 已知单进程峰值显存 (推荐)
.venv/bin/python3 agent/skills/compute/featurize/scripts/gpu_parallel_plan.py \
    --tasks 6 \
    --task-names "ms_multi_seed0,ms_multi_seed1,ms_multi_seed2,ms_uni_seed0,ms_uni_seed1,ms_uni_seed2" \
    --gpu-total-mb 24564 \
    --gpu-used-mb 0 \
    --per-process-mb 4096 \
    --cpu-cores 16 \
    --cpu-threads-per-task 2

# 模式 B: 无实测峰值时, 用 RNN 形状做保守估算, 然后先跑 1 个进程 smoke 校正
.venv/bin/python3 agent/skills/compute/featurize/scripts/gpu_parallel_plan.py \
    --tasks 6 \
    --gpu-total-mb 24564 \
    --estimate-rnn \
    --batch-size 4000 \
    --seq-len 30 \
    --input-dim 22 \
    --hidden-dim 64 \
    --num-layers 2 \
    --output-dim 64
```

### 3.3 执行围栏

- 若计划显示 `parallel_tasks=1` 且 GPU 利用率长期低于 40%, 必须重新审视瓶颈: DataLoader/CPU 预处理/I/O/模型太小/同步等待。
- **禁止用 `nvidia-smi utilization.gpu` 判断"还能塞几个进程"**: 实测单进程报 74%、2 并发报 98%, 而**无 MPS 时两者吞吐完全相同** —— 那 26% "空闲"不是自动可用的余量。上一条"利用率长期低于 40% 要审视瓶颈"仍有效, 但 40%~100% 区间的 util 读数不能用来推断并行余量; 判据只用单 ep 墙钟耗时。
- 若单进程显存占用低但 CPU 已满, 不继续加 GPU 进程; 优先优化数据预取、缓存和 numpy/pandas 预处理。
- 若多进程并行会导致日志不可读, 必须拆分 `logs/{factor}_{mode}_seed{N}.log` 和 `status.json`, 不允许只写一个混杂日志。
- 若用户要求"只跑后面 3 个因子 / 做完当前暂停", run 脚本必须支持任务队列和 pause-after-current, 不靠人工猜进度。
- 模型类因子回迁前必须运行 `.venv/bin/python3 -m quant_core.runtime.checkpoint_registry <checkpoint_root> --expected-seeds <N>`, 生成权重清单；缺 seed/year 时不能假装训练完成。

### 3.4 通用 SSH 第三方云 GPU 远程接管与多 Worker 调度技巧（原 AutoDL 经验合并）

> 原 `autodl` skill 已卸载，其通用 SSH 云实例运维与多进程调度经验统一收口于本节；**深度学习模型本身的构建、打包、显存预算、断点续训与训练循环规范统一以 [[agent/skills/compute/dl-train/SKILL.md|/auto-compute:dl-train]] 为唯一标准**。

1. **高 IO 盘与持久存储分离**：第三方云实例（如 Featurize `/home/featurize/work`、通用租卡本地 NVMe 数据盘）上，网盘/对象存储/共享存储仅作中转与备份；训练前先把高 IO 数据 staging 到本地数据盘，小文件多时优先 `tar` 流或 `rsync --whole-file --partial --inplace`（parquet 不做无效压缩）。已有另一台远端持有完整 matrix 时，优先远端间 SSH 拉取而非本地重传。
2. **环境继承与守护进程**：优先复用实例自带系统 Python/PyTorch（`--system-site-packages` 建增量 venv 只补小依赖），禁止默认重装 PyTorch/CUDA；长跑任务必须走 `tmux` / `screen`（兜底 `nohup`）守护，防 SSH 断连中止。
3. **动态内存感知派发与 OOM 恢复**：内存受限多任务批跑时，每次派发新 worker 前按 `floor((可用内存 - 预留内存) / (单任务内存 × 安全系数))` 控并发（外部已跑子任务按真实 RSS 计、刚启动子任务按估算占位防过冲）；若子进程被 SIGKILL/OOM 且未产出成品，自动重排队并递增预留内存，不误杀其他存活子进程；支持 `--skip-existing` 断点续跑。
4. **多实例分片与单向收集**：多机并行跑同一批因子/任务时，用互斥任务列表分片，**只同步轻量状态表、禁止多地结果互推**，结果仅做「远端 → 本地单向 collect」。调整并发只 `SIGSTOP`/平滑替换调度父进程，待当前批次产出落盘后再按新并发续跑。
5. **关机先探查不盲目重训**：实例重启/断连后优先 `status` / `collect` 核对远端持久目录产物与 `done` / `exit_code`，退出非 0 时先回收已有核心产物再查日志，不直接判定白跑。
6. **`cloud_deploy/` 所有权白名单（硬约束）**：`pack.py` 仅允许清空其生成的白名单条目（`manifest.json` / `code.tar.gz` / `code/` / `setup.sh` / `run.sh` / `data/`），严禁整目录 `rmtree(deploy_dir)` 误删研究员手写配置或脚本。
- `status=blocked`: 不上云, 先修 MANIFEST/model_update_policy/checkpoint_registry。

训练回收后必须把 checkpoint、year manifest、`checkpoint_registry.json`、logs/status 回收到 `.data/factor/code/<factor_code>/v{N}/artifacts/`, 再跑 `factor_standard update {FACTOR_CODE}` 生产 score。

### 3.5 CUDA MPS 启用与吞吐判据 (同卡多进程的前提)

Featurize 实例有 sudo、compute mode 为 Default、二进制在 `/usr/bin/nvidia-cuda-mps-{control,server}`。

```bash
export CUDA_MPS_PIPE_DIRECTORY=/tmp/nvidia-mps
export CUDA_MPS_LOG_DIRECTORY=/tmp/nvidia-mps-log
mkdir -p $CUDA_MPS_PIPE_DIRECTORY $CUDA_MPS_LOG_DIRECTORY
nvidia-cuda-mps-control -d
```

- **必须在启动训练进程之前 export** —— 子进程靠继承环境变量连上 MPS (dag 用 `base_env = dict(os.environ, ...)` 传给子进程)。
- **确认真的生效**: `pgrep -af nvidia-cuda-mps-server` 有输出才算客户端已连上。**只有 `-control` 守护、没有 `-server` 等于没生效**, 此时并行仍是时间片轮转。

**吞吐判据 (唯一可信口径)**: 固定同一份活, 量**单 ep 墙钟耗时**, 换算 `吞吐 = 并发数 / 单ep耗时`, 与单进程比。

| 配置 (RTX 5090, 同一份活) | 单 ep 耗时 | 吞吐 ep/s | 相对单进程 |
|---|---|---|---|
| 1 进程 | 74 s | 0.01351 | 1.00× |
| 2 并发 **无** MPS | 161 s | 0.01242 | 0.92× |
| 3 并发 **无** MPS | 245 s | 0.01224 | 0.91× |
| 2 并发 **开** MPS | 110.8 s | 0.01805 | **1.336×** |
| 3 并发 **开** MPS | 137.5 s | 0.02182 | **1.615×** |

**数值中立性**: MPS 只改 kernel 调度, 不改算法选择与归约顺序; 配合 `cudnn.deterministic=True` / `benchmark=False` 已实测中立 —— 某 seed 的某年跨"单进程→2 并发→3 并发"三个阶段, `best_R2` 与 best_epoch 始终不变、patience 单调累积、无断点 (前提是 P14 的 resume 恢复 numpy/torch/CUDA 三条 RNG 流)。故**可以中途切换并发度做实验而不污染结果**。

**成本口径: 按墙钟计费, 不按卡时。** 总卡时确与并发数无关, 但墙钟被压缩即直接省钱。评估任何并发/分卡方案一律按墙钟算, 不得只看"总卡时不变"就否掉并行 (2026-09-03 的实际教训: 曾据此错误否掉并行, 由用户纠正后重测才发现 MPS 缺失是真正原因)。

### 3.6 多实例横向扩容 (共享云盘)

#### ★★ 铁律: 先单卡跑通, 再租第二张 (用户 2026-09-08 明令)

**新代码路径的首次运行, 一律只租一张卡。** 确认全链路真的跑起来 —— build-pack 落盘并通过
readback → 训练进程起来 → **至少完成 1 个 epoch** —— 之后才允许租第二张横向扩容。

**代价是双倍的**: 2026-09-08 的 r6 首跑, agent 同时租两张 5090 去跑一条**从未跑通过的**
build-pack 路径 (6 通道 + 六套标签, 全新写的), 连续两次因 pack 越过 4 GiB 被静默截断而失败
—— 每次失败都是**两张卡一起空转计费**, 而第二张卡自始至终只在"等第一张建 pack",
一个 epoch 都没跑过。用户原话: 「等你解决完问题, 单卡正常运行后再租第二张。
毕竟你也没办法给我赚回这 3 块钱。」

**判据** —— 满足以下**任一**条即属"新路径", 必须单卡首跑:
① build-pack / 特征或标签构造逻辑有改动; ② 训练器文件的 `code_sha256` 变了;
③ 换了 round; ④ pack 结构或体积有实质变化; ⑤ 上一次同类任务失败过且原因未完全确认。
**只有在完全相同的代码 + 完全相同的 pack 上做纯粹横向扩容 (加 seed / 加变体),
才可以直接开多卡。**

**共享云盘让这条铁律几乎零成本**: 第一张卡建好的 pack 在 NFS 上, 第二张卡开机即用、
零重建零重传 —— 所以"先单卡后多卡"不浪费时间, 只是把故障时的风险敞口从 N 张卡降到 1 张。


同账号多实例共享 `/home/featurize/work` (同一 NFS, 各实例 `nfs_addr` 相同), 因此 matrix / pack / 持久 venv **新实例开机即用, 零重传零重装**。但:

- **必须按卡分配互不相交的训练单元 (seed / year / factor)**: 训练器的 checkpoint 归属锁多用 `fcntl.flock`, **跨 NFS 主机不可靠**, 不能靠它防两台机器同跑一个单元。
- 重启 dag 很便宜: 训练器见正式 checkpoint 存在即校验后跳过该单元, 故按卡重排单元不会重算。
- **一台机器即可看全部单元的产物** (共享盘), 故监控只需一条 SSH 连接; 分别连每台去读 checkpoint 是浪费。
- **SSH 密码认证会被限流**: 频繁连接触发 `Permission denied (publickey,password)`。探测间隔 ≥ 5 分钟; 出现该报错先怀疑限流而非配置错误。
- 跨卡型号可共用同一 venv: RTX 4090 (sm_89) 用为 5090 装的 torch cu128 正常运行 —— `get_arch_list()` 虽不含 sm_89, 靠同 major 族 sm_86 cubin 二进制兼容, 数值无异常。

## §4 两阶段模型: 离线准备 → 在线执行

```
┌─────────────────────────────────────────────────────────────┐
│ 离线准备（不开机，不计费）                                    │
│                                                             │
│  1. 上传 .data 数据集  → dataset_upload.py upload           │
│     → 通知用户去 Web 端手动触发预解压                        │
│  2. 等待预解压完成      → dataset_upload.py check --wait     │
│  3. 规划 GPU 并行       → gpu_parallel_plan.py              │
│  4. 打包代码            → pack.py pack {name}               │
│                                                             │
│  全部完成后才允许开机                                         │
└─────────────────────────────────────────────────────────────┘
                        │ 用户开机，获取 SSH
                        ▼
┌─────────────────────────────────────────────────────────────┐
│ 在线执行（开机，计费中）                                      │
│                                                             │
│  5. deploy 代码 + setup 环境（含自动 mount 数据集）            │
│  6. 复核 GPU 状态 + 并行计划                                  │
│  7. run 执行                                                │
│  8. collect 回收结果                                        │
│                                                             │
│  关机前先确认产物在云盘 /home/featurize/work；                │
│  若暂不 collect，也必须明确“可重开同 workspace 回收”           │
└─────────────────────────────────────────────────────────────┘
```

## §5 离线准备阶段

### 5.1 上传 .data 数据集

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/dataset_upload.py upload
```

入口脚本: [[agent/skills/compute/featurize/scripts/dataset_upload.py|dataset_upload.py]]。

### 5.2 预检 (手动触发预解压后)

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/dataset_upload.py check --wait
```

### 5.3 打包代码

```bash
# 分析依赖
.venv/bin/python3 agent/skills/compute/featurize/scripts/pack.py analyze {name}

# GPU 并行计划 (有 GPU 长跑时必做; 用法详见 §3.2 模式 A/B)
.venv/bin/python3 agent/skills/compute/featurize/scripts/gpu_parallel_plan.py --tasks {n} --gpu-total-mb {total} --per-process-mb {peak}

# 打包
.venv/bin/python3 agent/skills/compute/featurize/scripts/pack.py pack {name}

# 含预计算缓存 (中途 handoff)
.venv/bin/python3 agent/skills/compute/featurize/scripts/pack.py pack {name} --include-cache
```

产物结构:

```
{target_dir}/cloud_deploy/
├── manifest.json    # 打包清单 (含依赖分析、入口命令)
├── code.tar.gz      # 代码包 (<1 MB: quant_core + 目标代码 + runner 脚本)
├── code/config/     # 远端 settings.yaml (路径适配云端环境)
├── setup.sh         # 环境初始化 (数据集 mount + pip install)
├── run.sh           # 执行入口 (自动适配 factor/strategy runner)
└── data/matrix/     # matrix 数据符号链接
```

### 5.3.1 ★ cloud_deploy/ 目录所有权划分 (硬约束)

`cloud_deploy/` 是**共享目录, 不是纯构建产物目录** —— 工具产物与研究员手写的部署资产
同住一层, 两者所有权严格分离:

| 所有者 | 条目 | 生命周期 | 规则 |
|---|---|---|---|
| **pack.py** (工具) | `manifest.json` `code.tar.gz` `code/` `setup.sh` `run.sh` `data/` — 即 `pack.py#GENERATED_ENTRIES` | 每次 `pack` 清空重建 | 手写内容不得放进这 6 个条目; 放了就会在下次打包时丢失 |
| **研究员** (手写, 入 git) | 其余一切: `us_execution.py` 等真模块、`validate_*.py` 校验脚本、`run_*.sh` 平台运行脚本、`sitecustomize.py`、`settings.<platform>.yaml`、`*.md` runbook | 与 research 目录同寿, 由 git 管理 | **pack 只读不写**; 工具侧任何"清理"只能按白名单逐条删除 |

**工具侧铁律**: 禁止 `shutil.rmtree(deploy_dir)` / `rm -rf cloud_deploy` 之类的整目录清理。
清空只允许走 `pack.py#reset_generated()` 的 `GENERATED_ENTRIES` 白名单; 新增生成物必须
同步登记进该常量。回归门: `tests/test_cloud_deploy_pack_preserves_assets.py`（验证 `pack.py` 只清理 `GENERATED_ENTRIES` 白名单）。

> **历史教训 (2026-09-03)**: pack 曾把整个 `cloud_deploy/` 当构建产物 `rmtree` 重建,
> 一次 `pack.py pack <factor_name>` 删掉了研究项目 `cloud_deploy/`
> 下 25 个已入 git 的手写文件, 其中 `us_execution.py` 被该项目 SPEC §7.3 `run_identity`
> 的 SHA 组成显式引用 —— 删掉即 run identity 无从复算。当时靠 `git checkout --` 恢复;
> 未入 git 的部署资产则会彻底丢失。

> **归档说明**: 原多用户点对点交付工具 `handoff` 已归档至 `archive/multi_user/handoff/`；当前个人模式下，打包时仍必须严格保留手写部署资产。

[[agent/skills/compute/featurize/scripts/pack.py|pack.py]] 自动检测:

- 目标类型 (factor/strategy) 和用户
- GPU 依赖 (torch/lightgbm/etc.)
- Matrix 数据依赖 (见 §5.3.2 载荷集 / SPEC 咨询集)
- 入口命令 (factor → `run_factor.py` + `run_backtest.py`, strategy → `run_backtest.py`)
- 下一个 round 目录

### 5.3.2 ★ 载荷集 vs SPEC 咨询集 (上传体积的硬边界)

`analyze` / `pack` 把数据依赖分成两集输出, **只有载荷集会被 symlink 进
`cloud_deploy/data/` 并上传**:

| 集合 | 来源 | 是否上传 | 用途 |
|---|---|---|---|
| **载荷集 (payload)** | `factor_class.dependencies` + AST 实际读取 (`Dependency(...)` / `get_matrix(...)` / 已知源前缀的模块级字符串常量) + `--extra-*` 手工补充 | **是** | 远端跑得起来所需的最小数据集 |
| **SPEC 咨询集 (advisory)** | `SPEC.md` 反引号 matrix 名 (含 `a_{x,y}` 花括号集合展开) | **否** | 人审: 声明与实读是否一致 |

**为什么 SPEC 不进载荷**: SPEC §5 数据合约表是**跨历史文档** —— 既含已退役 matrix,
也含明确标注"中间层, 不直接消费"的溯源层。把它当部署清单会让每次上传翻倍:
`us_abcm_research` 实测载荷 **24 个 / 9.66 GB**, 并入 SPEC 后 **67 个 / 30.44 GB**
(SPEC 咨询集本身 63 个 / 28.36 GB, 与载荷交集 20 个); 而 featurize **单流实测
4.9 MB/s**, 多传的 20.8 GB 约合 **72 分钟**纯上传。

**两个方向的告警, 只有一个要拦**:

- `SPEC 声明但代码未读取` (spec_only) — 咨询性, 多为退役/溯源层, 不阻塞
- `合约漂移: 代码读取但 SPEC 未声明` (code_only) — **真正该拦的一向**。命中即说明
  代码消费了 SPEC 数据合约之外的 matrix, 应先补 SPEC §5 或改代码, 再上云

manifest.json 对应记 `spec_advisory` (含 `packed: false`) 与
`contract_drift.code_read_not_in_spec` 两节。

> **历史教训 (2026-09-03)**: `scan_spec_dep_candidates` 的正则字符类不含 `{ , }`,
> 导致 SPEC 的花括号集合写法**整行提不出任何候选** (不是漏一个)。
> `us_abcm_research` 真实被消费的 `fmp_us_security_static_{listed_date,delisted_date}`
> 因此长期不在依赖集里, 上云时静默缺表。修法是**工具适配文档** (加花括号展开),
> 不是改 SPEC 写法去迁就正则。

## §6 在线执行阶段

### §6.0 SSH 指令约束 (Featurize 平台, 不可跳过)

Featurize SSH 服务**只接受简单单行指令**。复杂命令（heredoc、多层引号嵌套、长 `python -c "..."`）会导致密码认证失败或连接被拒（实测 `sshpass -p` + heredoc 首次成功、第二次即 `Permission denied`；含双引号嵌套的 `python -c` 同样失败）。所有在线 SSH 操作必须遵守:

1. **每条 SSH 命令只做一件事**: 单行、不嵌套引号、不用 heredoc。
2. **复杂命令封装到本地脚本**: 用 `base64` 编码后 `echo $B64 | base64 -d | bash` 远端解码执行 (无引号问题, 可传任意复杂脚本含 heredoc/python EOF)。
3. **密码用 `SSHPASS` 环境变量 + `sshpass -e`**: 比 `sshpass -p 'pw'` 直接传更稳定 (scp `-p` 方式实测认证失败, 改 `-e` 即成功)。
4. **scp 上传文件用 `SSHPASS='pw' sshpass -e scp -P {port}`**: 若仍认证失败, 改用 base64 管道传输文本文件; 二进制包优先 scp。
5. **避免短时间频繁重连**: Featurize 对高频连接有限流, 复杂操作合并到一个脚本一次执行。

base64 传输模板 (复杂脚本首选):
```bash
B64=$(base64 -i /path/local_script.sh | tr -d '\n')
SSHPASS='pw' sshpass -e ssh -o PreferredAuthentications=password -o PubkeyAuthentication=no -p {port} {user}@{host} "echo $B64 | base64 -d | bash"
```

反模式 (实测会失败):
- `sshpass -p 'pw' ssh ... 'bash -s' <<'EOF' ... EOF` (heredoc, 高频连接易限流)
- `ssh ... 'python -c "import x; print(\"y\")"'` (引号嵌套致密码注入错乱)
- `sshpass -p 'pw' scp ...` (scp `-p` 传密码不稳, 用 `-e`)

### §6.0A 远端持久化与云盘纪律 (开机后第一步, 不可跳过)

Featurize 的 `/home/featurize/work` 是云盘语义的持久目录。实例重置/归还会清理云盘以外的数据；官方文档要求重要模型或代码必须存储在 `/home/featurize/work` 或下载到本地。维护导致的关机一般等价于机器重启, 磁盘数据通常不受影响。结论:

1. **所有 AQH 远端状态必须落在 `/home/featurize/work/aqh/`**: 代码、matrix、日志、结果、checkpoint、模型权重、checkpoint registry、持久 Python venv 都放这里。禁止把唯一副本放在 `/tmp`、`/root`、`/environment`、Notebook 临时目录或平台系统目录。
2. **关机不等于清除**: 用户说“关机/明早再跑”时, 默认假设 `/home/featurize/work/aqh` 会保留；下一次开机后优先 probe 该目录并继续 collect/resume, 不重新训练。
3. **主动清除才清除**: 只有用户明确说“清理远端 / 删除云盘 / 重置并丢弃 / 归还且不保留 / rm 远端结果”时, 才允许删除 `/home/featurize/work/aqh` 下的项目状态。删除前必须列出将删除的目录和不可恢复影响。
4. **训练完成判定以产物为准, 不以 run.sh 退出码一票否决**: 若 `score.parquet`、checkpoint、status/log 已写出, 但报告渲染或汇总失败, 必须判定为“核心训练完成、收尾失败”, 立刻 collect 核心产物, 再本地修复报告。
5. **关机前/失败后必须给出回收状态**: 汇报里要明确 `可立即 collect` / `可重开同 workspace collect` / `需要重训` 三选一, 并说明依据。

6. **★ 云盘只有 100G 且跨实例共享 —— 写大 pack 前必须验空间** (2026-09-08 实测故障): `_atomic_torch_save` 走「写 tmp → os.replace」, 需要**两份空间**。云盘剩 15G 时构建 ~6G 的 pack, 文件写到 3.86 GiB 被**静默截断** —— 磁盘写满不抛异常, 产出一个大小可观但 zip 中央目录缺失的坏文件, 只有 readback 才暴露 (`RuntimeError: PytorchStreamReader failed reading zip archive: failed finding central directory`); 当时两张卡同时失败并继续空转计费。**run 脚本必须前置硬门**:

```bash
FREE_GB=$(df -BG --output=avail /home/featurize/work | tail -1 | tr -dc '0-9')
NEED_GB=14   # pack 体积 x2 (原子写峰值) + 余量
[ "${FREE_GB:-0}" -lt "$NEED_GB" ] && { echo "云盘空间不足"; exit 1; }
```

**可安全清理的对象** (按收益排序): ① 旧 round 的 `pack_*.pt` —— 前提是**本地已有该轮 checkpoint 与 serving**(删前逐轮核对文件数); pack 是可重建中间件, 但 `pack_sha256` 跨架构不可复现, 故删后无法本地复算该轮推理, 只影响"重算"不影响已落盘结论。② `archive/` 旧归档。③ 已收束项目的 `.data/cache/*_packs/`。④ **当前研究链不引用的 matrix 源** —— 判据是 `_preflight_matrix_names()` 的实际清单 + `grep -hoE '"(gild|fmp|ricequant|wind)_[a-z0-9_]+"' feature_*.py train_*.py`, **不要按 pack.py 的载荷集判断** (它 AST 扫整个 exploration/, 会把一次性分析脚本与本地评价脚本的依赖也算进去)。⑤ 注意 **NFS 的 `df` 统计有延迟**, 删除后可能仍显示旧值, `sync` 后或稍等再查。

开机后持久状态探测:

```bash
ssh -p {port} featurize@workspace.featurize.cn \
  'test -d /home/featurize/work/aqh && find /home/featurize/work/aqh -maxdepth 3 -type f | sed "s#^#/##" | head -80'

# 或使用标准脚本, 会同时检查 results/ 与 code/.../rounds 事实源
.venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py probe --target {name}
```

若发现上次 run 的 `rounds/rN/factors/*/score.parquet` 或 `rounds/rN/checkpoints/**` 已存在, 默认进入 `collect` 或断点续跑, 不得重新 deploy 覆盖旧产物。确需重新 deploy 时, 先把旧产物移动到 `/home/featurize/work/aqh/archive/<timestamp>/` 或本地回收后再覆盖。

### 6.0 远端既有 Python/PyTorch 环境复核 (开机后第一步, 不可跳过)

Featurize workspace 通常已经带可用的系统 Python + PyTorch CUDA 环境。**不要在开机后默认重建 `.venv` 或重装 torch**；torch / cudnn / cublas 体积大, 在 NFS workdir 复制会严重浪费计费时间, 还可能留下半安装坏环境。

当前已验证的优先路径:

| 路径 | 用途 | 规则 |
|---|---|---|
| `/environment/miniconda3/bin/python` | Featurize 预置 Python | **远端运行优先使用**; 若能 `import torch` 且 `torch.cuda.is_available()` 为 True, 直接跳过 PyTorch 安装 |
| `/environment/miniconda3/envs/system/bin/python` | 平台系统服务环境 | 仅用于平台服务观测, 不作为训练默认入口 |
| `/home/featurize/work/aqh/envs/aqh-5090/bin/python` | **Blackwell (RTX 5090 / sm_120) 专用** | ★ **租 5090 时必须用它**, 见下方「6.0.1 Blackwell 适配」; torch 2.8.0+cu128, arch list 含 sm_100/sm_120 |
| `/home/featurize/work/aqh/envs/aqh-system-site/bin/python` | AQH 持久 venv | **小依赖缺失时优先创建/复用**; 使用 `--system-site-packages` 继承系统 PyTorch, 小依赖装这里, 关机后继续存在。⚠️ 其 torch 是 2.5.1+cu121, **在 5090 上不可用** |
| `/home/featurize/work/aqh/code/.venv/bin/python` | 旧项目自建 venv | 仅兼容旧任务; 新任务不要把唯一环境放在会被 deploy 覆盖的 `code/.venv`; 若目录存在但无 `bin/python`, 视为坏环境, 先改名留存再重建 |

开机后先执行只读探测。★ **必须实测一次 kernel, 不能只看 `torch.cuda.is_available()`** —— 原因见 6.0.1:

```bash
ssh -p {port} featurize@workspace.featurize.cn \
  '/environment/miniconda3/bin/python -c "
import sys, torch
print(sys.executable, torch.__version__)
print(\"arch list:\", torch.cuda.get_arch_list())
print(\"available:\", torch.cuda.is_available())
if torch.cuda.is_available():
    cap = torch.cuda.get_device_capability(0)
    print(\"device:\", torch.cuda.get_device_name(0), f\"sm_{cap[0]}{cap[1]}\")
    try:
        x = torch.randn(2048, 2048, device=\"cuda\"); print(\"kernel OK:\", float((x@x).sum()))
    except RuntimeError as e:
        print(\"KERNEL FAIL:\", e)
"'
```

判定:
- PASS: run 脚本必须显式使用 `PY_BIN=/environment/miniconda3/bin/python` 或默认优先该路径; **跳过** `sync.py setup` 中的 PyTorch 安装, 只做 deploy → data-align → run → collect.
- PARTIAL: 若 PyTorch 可用但 AQH 基础依赖缺失, 创建/复用 `/home/featurize/work/aqh/envs/aqh-system-site` 持久 venv, 只补缺失的小依赖包, **禁止顺手重装 torch**。本项目常见最小依赖为 `pyarrow scipy pyyaml loguru matplotlib`; 缺哪个装哪个。
- FAIL: 只有预置 Python 不可用或 PyTorch/CUDA 不可用时, 才允许进入 `sync.py setup`; setup 也必须先 mount 数据集和检查已有环境, 不能无条件安装 PyTorch.
- 如果远端已有 `.venv` 但不可执行, 不要继续在坏 `.venv` 上 pip/uv 安装; 先 `mv .venv .venv.broken.<timestamp>` 留存, 再按需重建。重建目标优先放 `/home/featurize/work/aqh/envs/`, 不放 `code/.venv`。

基础依赖探测 / 最小补包:

```bash
ssh -p {port} featurize@workspace.featurize.cn \
  'cd /home/featurize/work/aqh/code && PYTHONPATH=/home/featurize/work/aqh/code /environment/miniconda3/bin/python -c "import torch,pandas,pyarrow,scipy,yaml,loguru,matplotlib; from quant_core.scorer import grouping_test, ic_score; print(\"env_ok\", torch.__version__, torch.cuda.is_available())"'

# 只在缺包时执行; 不包含 torch; 小依赖装到持久 venv
ssh -p {port} featurize@workspace.featurize.cn \
  'cd /home/featurize/work/aqh && /environment/miniconda3/bin/python -m venv --system-site-packages envs/aqh-system-site && envs/aqh-system-site/bin/python -m pip install -i https://mirrors.tuna.tsinghua.edu.cn/pypi/web/simple pyarrow scipy pyyaml loguru matplotlib'
```

### 6.0.1 ★ Blackwell (RTX 5090) 适配 — `is_available()` 会骗人

**现象** (2026-09-07 us_rnn_research 实测): RTX 5090 是 Blackwell 架构, 计算能力 **sm_120**。
Featurize 的系统 Python 与 AQH 既有持久 venv 的 torch 都**编译时不含 sm_120 kernel**:

| 环境 | torch | `get_arch_list()` | `is_available()` | 实际跑 kernel |
|---|---|---|---|---|
| `/environment/miniconda3/bin/python` (系统) | 2.2.2+cu121 | sm_50…**sm_90** | **True** | ❌ `RuntimeError: no kernel image is available for execution on the device` |
| `envs/aqh-system-site` | 2.5.1+cu121 | sm_80/86/**90** | **True** | ❌ 同上 |
| **`envs/aqh-5090`** | **2.8.0+cu128** | sm_90/**sm_100**/**sm_120** | True | ✅ 实测 matmul 通过 |

**关键陷阱**: `torch.cuda.is_available()` 只检查驱动能否枚举设备, **返回 True 与能否执行 kernel 无关**。
按 6.0 原判定 (只看 `is_available()`) 会把系统 Python 判成 PASS, 然后在训练第一个 batch 才炸,
且错误发生在 GPU 异步执行点、堆栈可能指向无关代码 —— 白烧开机时间。

**规则**:

1. 探测**必须包含一次真实 kernel 执行** (见 6.0 探测命令), 不接受只看 `is_available()`。
2. 判定用 `sm_{major}{minor} in torch.cuda.get_arch_list()`, 而不是 torch 版本号。
3. 租 5090 (及后续 Blackwell 卡) 时, run 脚本的 `PY` 一律指向 `envs/aqh-5090/bin/python3`。
   远端 `/home/featurize/work/aqh/PY_BIN` 文件记录了当前应使用的解释器路径, 可直接读取。
4. `envs/aqh-5090` 在 NFS 云盘上, **同账号多实例共享、开机即用**, 不需要重装 (§3.6)。
   若日后出现更新的架构 (sm_130+), 按同样方式新建 `envs/aqh-<arch>`, **不要覆盖既有环境** ——
   老卡实例还在用它。
5. run 脚本应把这条做成**硬门**: 启动训练前先跑一次 `x @ x`, 不通过就 `exit 1`,
   而不是让它在第一个 batch 才暴露。参考实现:
   `factor/<factor_name>/cloud_deploy/run_r{N}_featurize.sh` 的「前置检查」段。

### 6.1 部署 + 初始化

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py deploy \
    --remote {alias} \
    --ssh "ssh -p {port} {user}@{host}" \
    --target {name}

.venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py setup \
    --ssh "ssh -p {port} {user}@{host}"
```

`setup` 不是必跑步骤: 只有 §6.0 探测失败、数据集未挂载、或依赖确实缺失时才执行。若 §6.0 PASS, 在线路径应改为:

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py deploy --target {name}
.venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py data-align --target {name}
PY_BIN=/environment/miniconda3/bin/python bash /home/featurize/work/aqh/run.sh
```

若 §6.0 为 PARTIAL 且创建了持久 venv, 运行入口必须改为:

```bash
PY_BIN=/home/featurize/work/aqh/envs/aqh-system-site/bin/python \
  bash /home/featurize/work/aqh/run.sh
```

入口脚本: [[agent/skills/compute/featurize/scripts/sync.py|sync.py]]。

### 6.2 数据对齐 (可选)

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py data-align \
    --target {name} [--dry-run]
```

### 6.3 GPU 状态复核 + 并行计划复核

```bash
# 远端查 GPU 总显存 / 已占用 / 利用率
nvidia-smi --query-gpu=memory.total,memory.used,utilization.gpu --format=csv,noheader,nounits

# 用实际 GPU used 修正并行计划 (注意 --gpu-used-mb 实测值, 区别于 §3.2 模式 A 的 0)
.venv/bin/python3 agent/skills/compute/featurize/scripts/gpu_parallel_plan.py \
    --tasks {task_count} \
    --gpu-total-mb {gpu_total_mb} \
    --gpu-used-mb {gpu_used_mb} \
    --per-process-mb {measured_or_estimated_mb} \
    --cpu-cores {cpu_cores}
```

### 6.4 远程执行

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py run \
    --target {name}
```

### 6.5 回收结果

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py collect \
    --target {name}
```

collect 失败或 run 退出码非 0 时, 不得直接判断“白跑/需要重训”。必须先只读检查远端云盘:

```bash
ROUND=/home/featurize/work/aqh/code/factor/{user}/{name}/rounds/r{N}
find "$ROUND/factors" -maxdepth 2 -name score.parquet -print
find "$ROUND/checkpoints" -type f \( -name "*.pt" -o -name "*manifest.json" \) | wc -l
find "$ROUND/logs" -maxdepth 1 -type f -print
```

若核心产物存在, 立即优先回收 `factors/`、`checkpoints/`、`logs/`、`progress*.json`、`*_status.json`；报告或汇总可本地修复后补跑。只有核心产物缺失且日志显示训练未完成/不可恢复时, 才允许建议重训。

`sync.py collect` 必须同时尝试回收:
- `/home/featurize/work/aqh/results/{name}/`
- `/home/featurize/work/aqh/code/{round_dir}/`

`sync.py full` / `sync.py handoff` 即使 `run.sh` 非 0, 也必须先执行 collect, 再以非 0 状态退出。

用户已关机时, 不说“无法回收”作为结论；应说“同 workspace 重开后先 collect, 不重训”, 并列出需要回收的远端路径。只有用户确认实例/云盘已被主动清除, 才判定远端产物丢失。

### 6.6 释放实例前检查清单 (不可跳过)

释放 (退还) 不可逆; **实例本地盘立即销毁, 只有 `/home/featurize/work` 保留** —— 平台确认弹窗原话: "退还之后该服务器中除 Work 目录之外的文件都会立即销毁"。

- [ ] **训练之外的下游步骤是否已在远端跑完?** 训练编排 (`dag` / `train-stage1`) **不包含推理** —— serving / score 是独立命令 (`cmd_infer`)。**2026-09-03 的实际失误**: 40 个年份 checkpoint 训完即释放两台实例, 收尾清单只写了"回传 checkpoint → 校验 → 报告 → 释放", 漏了"跑 infer 产 serving"; 事后要做分组回测才发现 serving 从未产出。凡后续要用模型出分 / 回测 / 归因的, **推理必须在释放前于远端完成** —— 那时 GPU 可用、且用的就是训练时那份 pack。
- [ ] **pack 等大件已回传, 或确认能从 Work 取回?** `pack_sha256` 跨架构不可复现 (见下), 所以"本地重建一份"**不是等价替代**。
- [ ] 核心产物 (`checkpoints/` / `results/` / `logs/`) 已回传并**逐字节校验** (md5/sha 对比; 不要看体积 —— `du` 在 NFS 挂载上报数不可靠, 同一份数据本地报 19M 远端报 23M)。
- [ ] 需要远端数据的交付物 (报告 / 图表 / 汇总) 已产出并发布**之后**再释放。
- [ ] 多实例时**先释放贵的卡**, 保留便宜那台做最后取数 (共享盘任一台都能取)。
- [ ] Web 端退还时做 **DOM 硬校验**: 目标卡片须含目标实例 ID **且不含**其他实例 ID、退还按钮唯一; 确认按钮的祖先链须含确认文案; **命中数不为 1 就拒绝点击**。同页多张卡的按钮 class 完全相同, 按 class 选择器点击会命中错误的卡 —— 曾因此在开卡时打开了另一张卡的弹窗, 差一步就多租一台。

**★ `pack_sha256` 跨架构不可复现**: 训练器的 `_validate_checkpoint` 是 fail-closed 门, identity 元组含 `pack_sha256`, 要求 serving 用的 pack 与训练时**逐位相同**。而 KNN 相关矩阵、scaler、标签这类大规模归约的求和顺序随 BLAS 实现而变, 所以 **x86_64 Linux 训练 → macOS ARM 本地重建的 pack 必然不同 sha**。2026-09-04 实测: pack 依赖的 9 个 matrix 全未变、形状与 universe 审计全同、三个文件的 `code_sha256` 也全同, **只有浮点内容有差**。同机 CPU vs CUDA 的 `knn-parity` 逐位一致性**不能外推到跨架构**。

因此两条路: ① 释放前把原 pack 一起回传 (推荐); ② 若已释放且必须本地消费, 只能在**独立驱动脚本**里放行 `pack_sha256` 这一项 (identity 其余各项仍严格比对、训练器本体不改), 并把该偏差随下游结论一起声明 —— 参考 `factor/<user>/<factor_name>/exploration/infer_local_cpu.py` 的 docstring 写法。

## §7 一键 Handoff

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py handoff \
    --target {name}
```

自动: 打包(含 _cache) → deploy → setup(mount 数据集) → upload-cache → data-align → run → collect。

中途断点续传/缓存刷新见 [[agent/skills/compute/featurize/scripts/cache_refresh.py|cache_refresh.py]]。

## §8 远端目录结构

```
/home/featurize/work/aqh/
├── code/                      # code.tar.gz 解压
│   ├── quant_core/
│   ├── factor/...    # 或 strategy/...
│   ├── agent/skills/.../scripts/run_factor.py
│   ├── agent/skills/.../scripts/run_backtest.py
│   ├── config/settings.yaml
│   └── .data → ../.data       # symlink
├── .data/
│   └── matrix/                # NFS mount 或 rsync 的 matrix 文件
├── envs/
│   └── aqh-system-site/        # 持久 venv, 继承系统 PyTorch + 小依赖
├── archive/
│   └── <timestamp>/            # 覆盖 deploy 前临时保留旧产物
└── results/                   # 产出物 (collect 时拉回本地)
```

`/home/featurize/work/aqh` 是远端事实源。关机、维护重启、短暂断连后, 先检查该目录再决定动作。不要把唯一产物依赖 `results/` 复制是否完成; `code/.../rounds/rN/` 内的 factor/checkpoint/log 也是必须回收的事实源。

## §9 配置文件

`config/auto_compute.yaml` (gitignored):

```yaml
featurize:
  default_remote: nvda40902
  api_token: "xxx"
  user_id: "xxx"
  dataset_uuid: "e4048896-..."
  remotes:
    nvda40901:
      ssh:
        host: "workspace.featurize.cn"
        port: 23562
        user: "featurize"
        password: "xxx"
    nvda40902:
      ssh:
        host: "workspace.featurize.cn"
        port: 34963
        user: "featurize"
        password: "xxx"
```

`sync.py` 所有子命令支持 `--remote <alias>`；未显式传入时读取 `featurize.default_remote`，再 fallback 到第一个 `remotes` 条目，最后兼容旧版单远端 `featurize.ssh`。`pack.py` 会按 `FEATURIZE_REMOTE` 或 `default_remote` 读取远端专属 `dataset_uuid`，没有远端专属值时 fallback 到顶层 `featurize.dataset_uuid`。

## §10 深度学习训练工程标准 (P14)

> 对应 [[agents.md#P14\|P14 硬约束]]。完整深度学习工程规范与本地两道硬门禁（`check_trainer.py` + `gpu_budget.py`）见 [[agent/skills/compute/dl-train/SKILL.md|/auto-compute:dl-train]]；部署到此平台的深度模型训练器 (`train_*.py`) 必须满足以下两项, 否则不得上云。

### ep 级中继保护

- 每个 (model_unit, seed) 训练单元, epoch 末保存 `<ckpt>.resume.pt` (model + optimizer + epoch + best_state + best_r2 + best_epoch + patience)
- 原子写入: `tmp → os.replace`, 新 ep 覆盖旧文件
- 重启时: resume 存在 → 加载并从 `epoch+1` 续训 (优先于 warm-start); resume 不存在 → 走 warm-start
- 正式 checkpoint 保存后 `resume.unlink(missing_ok=True)`
- 参考实现: `factor/<factor_name>/exploration/train_r{N}.py`（通用骨架见 `agent/skills/compute/dl-train/references/pseudocode_trainer_loop.md`）

### GPU 全调度

- `_GpuPack`: pack 常驻 GPU (fields/close/labels/scaler 一次性 `to(device)`)
- `_batch_gpu`: torch 版 sample 构建 (无 numpy), 全在 GPU 完成窗口切片/÷close/clip/normalize
- 训练循环: GPU tensor 累积 loss, epoch 末 `.cpu()` 一次同步
- CPU fallback: 仅 `device.type != "cuda"` 时走旧 numpy 路径 (selftest/无 GPU)
- 参考实现: 同上 (`_GpuPack` / `_batch_gpu` / `train_one`)

### 部署前检查清单

- [ ] `_resume_path` + `_save_resume` 存在且被 `train_one` 调用
- [ ] resume 加载优先于 warm-start (start_epoch 从 resume 恢复)
- [ ] `_GpuPack` 在 `device.type == "cuda"` 时创建
- [ ] `_batch_gpu` 返回全 GPU tensor (无 `torch.from_numpy`)
- [ ] CPU fallback 路径保留 (selftest 可跑)

## §11 ASK 触发点

- 数据集上传完成 → "请在 Web 端触发预解压"
- 预检未通过 → "数据集尚未预解压完成"
- 未提供 SSH → "请从 Featurize 面板复制 SSH 命令"
- 无 GPU 代码 → "该任务无 GPU 需求，确认是否仍要云端执行？"
- 用户要求关机/暂停但远端核心产物尚未 collect → 必须汇报远端产物是否已在 `/home/featurize/work/aqh` 持久落盘, 并提示“可重开同 workspace 回收 / 不需要重训”或“尚未完成, 不建议关机”
- 用户要求清理远端状态 → 必须列出将删除的 `/home/featurize/work/aqh` 子目录和不可恢复影响后再执行
- 用户要求释放/退还实例 → 先走 §6.6 清单; **尤其确认"训练之外的下游步骤 (推理/出分) 是否已在远端跑完"**, 以及需要远端数据的交付物是否已产出。清单未过就释放属不可逆损失。

## §12 关联资源

| 类型 | 资源 | 用途 |
|------|------|------|
| 脚本 (本 skill) | [[agent/skills/compute/featurize/scripts/dataset_upload.py\|dataset_upload.py]] | 数据集上传 + 预解压预检 (§5.1 / §5.2) |
| 脚本 (本 skill) | [[agent/skills/compute/featurize/scripts/gpu_parallel_plan.py\|gpu_parallel_plan.py]] | GPU 并行资源规划 (§3.2 / §5.3 / §6.3) |
| 脚本 (本 skill) | [[agent/skills/compute/featurize/scripts/pack.py\|pack.py]] | 代码打包 + 目标类型/依赖自动检测 (§1 / §5.3) |
| 脚本 (本 skill) | [[agent/skills/compute/featurize/scripts/sync.py\|sync.py]] | deploy / setup / data-align / run / collect / handoff (§6 / §7) |
| 脚本 (本 skill) | [[agent/skills/compute/featurize/scripts/cache_refresh.py\|cache_refresh.py]] | 远端缓存刷新 / 断点续传辅助 (§7) |
| Python API | `quant_core.runtime.checkpoint_registry` | 模型类因子回迁前注册 checkpoint 清单 (§3.3 围栏) |
| Python 模块 | `quant_core.runtime.gpu_parallel` | gpu_parallel_plan.py 的核心计算后端 (§3.2) |
| 系统工具 | `/usr/bin/nvidia-cuda-mps-{control,server}` | 同卡多进程并行的前提; 启用与吞吐判据见 §3.5 |
| 参考实现 | `factor/<name>/exploration/infer_local_cpu.py` | 已释放实例后本地消费 serving 的驱动: 只放行 `pack_sha256` 一项、docstring 完整声明偏差 (§6.6) |
| Python 工具 | `concurrent.futures.ProcessPoolExecutor` | 门槛 A FAIL 时的本地多进程备选 (§2) |
| 配置文件 | `config/auto_compute.yaml#featurize` | api_token / dataset_uuid / remotes / ssh (gitignored, §9) |
| 派生产物 | `<target>/cloud_deploy/manifest.json` | 打包清单 + 依赖分析 + 入口命令 (§5.3) |
| 派生产物 | `<target>/cloud_deploy/code.tar.gz` | 代码包 (§5.3) |
| 派生产物 | `<target>/cloud_deploy/setup.sh + run.sh` | 远端入口脚本 (§5.3) |
| 派生产物 | `<target>/cloud_deploy/results/` | collect 后回收 (§6.5) |
| 派生产物 | `rounds/r{N}/factors/{FACTOR_CODE}/checkpoints/ + status.json + logs/` | 训练阶段产物 (§3.3 围栏要求拆分日志) |
| 派生产物 | `rounds/r{N}/checkpoint_registry.json` | 模型类因子回迁清单 (§3.3 围栏) |
| 远端目录 | `/home/featurize/work/aqh/{code,.data,results}/` | 部署+执行+产物布局 (§8) |
