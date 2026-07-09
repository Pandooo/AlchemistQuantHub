---
name: featurize
description: 云GPU计算工具 (Featurize 平台)。将因子/策略代码+数据打包、同步到 Featurize 云平台、远程执行、回收结果。触发词：/auto-compute:featurize、云计算、GPU训练
argument-hint: [name] [--ssh "ssh命令"]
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
| factor | `factor/{user}/{name}/` | `exploration/factor.py` | `run_factor.py` + `run_backtest.py` |
| strategy | `strategy/{user}/{style}/{name}/` | `exploration/strategy.py` | `run_backtest.py` |

[[agent/skills/compute/featurize/scripts/pack.py|pack.py]] 自动检测目标类型，无需手动指定。

## §2 前置硬门槛 A — GPU 必要性 (不可跳过)

**pack/deploy/run 任何一步之前, 必须验证两条, 任一不满足 → ABORT + 建议本地并行**:

1. **代码里有 GPU 调用**: `grep 'import torch|cupy|tensorflow|jax|mlx'` — 必须存在
2. **瓶颈是 GPU 可加速的**: 纯 numpy/pandas 循环不会因 GPU 变快

快速自检:

```bash
TARGET_DIR="factor/{user}/{name}/exploration"   # 或 strategy/...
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
- 若单进程显存占用低但 CPU 已满, 不继续加 GPU 进程; 优先优化数据预取、缓存和 numpy/pandas 预处理。
- 若多进程并行会导致日志不可读, 必须拆分 `logs/{factor}_{mode}_seed{N}.log` 和 `status.json`, 不允许只写一个混杂日志。
- 若用户要求"只跑后面 3 个因子 / 做完当前暂停", run 脚本必须支持任务队列和 pause-after-current, 不靠人工猜进度。
- 模型类因子回迁前必须运行 `.venv/bin/python3 -m quant_core.runtime.checkpoint_registry <checkpoint_root> --expected-seeds <N>`, 生成权重清单；缺 seed/year 时不能假装训练完成。

### 3.4 standard 模型因子训练计划入口

standard 模型因子不再由 `factor_standard update` 隐式冷启动训练。上云前必须先生成模型更新计划:

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python3 -m data.pipeline.sources.factor_standard.cli plan-model {FACTOR_CODE} --write
```

判定:
- `status=ready_to_infer`: 不需要 Featurize, 直接跑 `factor_standard update {FACTOR_CODE}`。
- `status=requires_training`: 读取 `model_plan_path`, 打包对应 standard factor 的 `train.py`、matrix、cache artifacts, 在远端执行 `train.py --plan <plan.json>`。
- `status=blocked`: 不上云, 先修 MANIFEST/model_update_policy/checkpoint_registry。

训练回收后必须把 checkpoint、year manifest、`checkpoint_registry.json`、logs/status 回收到 `.data/factor/code/<style>/<factor>/v{N}/artifacts/`, 再跑 `factor_standard update {FACTOR_CODE}` 生产 score。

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
├── setup.sh         # 环境初始化 (数据集 mount + pip install)
├── run.sh           # 执行入口 (自动适配 factor/strategy runner)
└── data/matrix/     # matrix 数据符号链接
```

[[agent/skills/compute/featurize/scripts/pack.py|pack.py]] 自动检测:

- 目标类型 (factor/strategy) 和用户
- GPU 依赖 (torch/lightgbm/etc.)
- Matrix 数据依赖 (从 `Dependency("name")` 和 `get_matrix("name")` 扫描)
- 入口命令 (factor → `run_factor.py` + `run_backtest.py`, strategy → `run_backtest.py`)
- 下一个 round 目录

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
| `/home/featurize/work/aqh/envs/aqh-system-site/bin/python` | AQH 持久 venv | **小依赖缺失时优先创建/复用**; 使用 `--system-site-packages` 继承系统 PyTorch, 小依赖装这里, 关机后继续存在 |
| `/home/featurize/work/aqh/code/.venv/bin/python` | 旧项目自建 venv | 仅兼容旧任务; 新任务不要把唯一环境放在会被 deploy 覆盖的 `code/.venv`; 若目录存在但无 `bin/python`, 视为坏环境, 先改名留存再重建 |

开机后先执行只读探测:

```bash
ssh -p {port} featurize@workspace.featurize.cn \
  '/environment/miniconda3/bin/python -c "import sys, torch; print(sys.executable); print(torch.__version__); print(torch.cuda.is_available()); print(torch.cuda.get_device_name(0) if torch.cuda.is_available() else \"NO_CUDA\")"'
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

> 对应 [[agents.md#P14\|P14 硬约束]]。部署到此平台的深度模型训练器 (`train_*.py`) 必须满足以下两项, 否则不得上云。

### ep 级中继保护

- 每个 (model_unit, seed) 训练单元, epoch 末保存 `<ckpt>.resume.pt` (model + optimizer + epoch + best_state + best_r2 + best_epoch + patience)
- 原子写入: `tmp → os.replace`, 新 ep 覆盖旧文件
- 重启时: resume 存在 → 加载并从 `epoch+1` 续训 (优先于 warm-start); resume 不存在 → 走 warm-start
- 正式 checkpoint 保存后 `resume.unlink(missing_ok=True)`
- 参考实现: `factor/panyue/abcm_research/exploration/train_r2.py` (`_resume_path` / `_save_resume` / `train_one`)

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
| Python 工具 | `concurrent.futures.ProcessPoolExecutor` | 门槛 A FAIL 时的本地多进程备选 (§2) |
| 配置文件 | `config/auto_compute.yaml#featurize` | api_token / dataset_uuid / remotes / ssh (gitignored, §9) |
| 派生产物 | `<target>/cloud_deploy/manifest.json` | 打包清单 + 依赖分析 + 入口命令 (§5.3) |
| 派生产物 | `<target>/cloud_deploy/code.tar.gz` | 代码包 (§5.3) |
| 派生产物 | `<target>/cloud_deploy/setup.sh + run.sh` | 远端入口脚本 (§5.3) |
| 派生产物 | `<target>/cloud_deploy/results/` | collect 后回收 (§6.5) |
| 派生产物 | `rounds/r{N}/factors/{FACTOR_CODE}/checkpoints/ + status.json + logs/` | 训练阶段产物 (§3.3 围栏要求拆分日志) |
| 派生产物 | `rounds/r{N}/checkpoint_registry.json` | 模型类因子回迁清单 (§3.3 围栏) |
| 远端目录 | `/home/featurize/work/aqh/{code,.data,results}/` | 部署+执行+产物布局 (§8) |
