---
name: autodl
description: 云GPU计算工具 (AutoDL 平台)。将 AQH 因子/策略代码+matrix/temp_matrix/cache 打包，经 SSH/密码连接 AutoDL，上传数据、配置环境、守护进程多进程训练并回收结果。触发词：/auto-compute:autodl、AutoDL、云计算、GPU训练、SSH接管
argument-hint: [name] [--ssh "ssh -p PORT root@HOST"]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: forward
depends-on:
  - "factor/construct + factor/backtest 已就绪 (target=factor 时)"
  - "strategy/construct + strategy/backtest 已就绪 (target=strategy 时)"
  - "用户已在 AutoDL 面板开机并提供 SSH 命令 + 密码或已配置免密"
produces:
  - "<target>/cloud_deploy/manifest.json (打包清单 + 依赖分析 + 入口命令)"
  - "<target>/cloud_deploy/code.tar.gz (代码包)"
  - "<target>/cloud_deploy/setup.sh + run.sh (AutoDL 远端入口脚本)"
  - "<target>/cloud_deploy/results/ 或 rounds/r{N}/ (collect 后回收的产物)"
  - "/root/autodl-tmp/aqh/{code,.data,results,run_state}/ (远端执行事实源, 含 .data/matrix + .data/temp_matrix)"
  - "/root/autodl-fs/aqh/results/ (如挂载文件存储则备份结果)"
skip-allowed: true
---

# /auto-compute:autodl — 云GPU计算 (AutoDL 平台)

> **适用场景**: 用户已开好 AutoDL 实例并提供 SSH 命令和密码，希望 agent 接管后自动打包本地训练内容、上传、配置环境、以守护进程运行并回收结果。
>
> **与 Featurize 对齐**: 命令面保持 `pack → deploy → setup → data-align → run → collect → handoff`，差异只在 AutoDL 的远端目录、SSH 密码、网盘/文件存储和守护进程策略。

## §1 官方约束摘要

本 skill 依据 AutoDL 官方文档固化以下规则:

| 主题 | 规则 |
|---|---|
| SSH | 用户复制形如 `ssh -p PORT root@HOST` 的登录命令；用户名通常是 `root`，密码输入时终端不显示字符。官方提示 SSH 长任务需使用 `screen/tmux` 守护，避免断连终止。参考: [SSH](https://www.autodl.com/docs/ssh/) |
| 上传/下载 | scp/rsync 必须在本地执行；scp 端口参数是 `-P`。小文件多时优先 tar 流或 rsync。参考: [上传数据](https://www.autodl.com/docs/scp/) / [下载数据](https://www.autodl.com/docs/down/) |
| 实例目录 | 高 IO 数据盘是 `/root/autodl-tmp`；文件存储是 `/root/autodl-fs`；公共数据只读 `/root/autodl-pub`；JupyterLab 工作目录是 `/root`。参考: [实例目录](https://www.autodl.com/docs/env/) |
| 数据保留 | 实例开关机不丢数据和环境；连续关机 15 天实例会释放且数据清空。本地数据盘无冗余，重要结果需 collect 或备份到文件存储/本地。参考: [实例数据](https://www.autodl.com/docs/instance_data/) |
| 公网网盘 | 公网网盘通过 AutoPanel 连接阿里云盘/夸克/百度/OSS，适合大数据传输；下载到实例默认落 `/root/autodl-tmp`。参考: [公网网盘](https://www.autodl.com/docs/netdisk/) |
| AutoDL 网盘 | `/root/autodl-nas` 可在同地区实例间共享；性能比数据盘差，训练前先拷贝到 `/root/autodl-tmp`。参考: [网盘](https://www.autodl.com/docs/nas/) |
| 文件存储 | `/root/autodl-fs` 跨实例共享、可靠性高但 IO 一般；训练时高 IO 数据先复制到本地数据盘。参考: [文件存储](https://www.autodl.com/docs/fs/) |
| 环境 | Miniconda 路径通常是 `/root/miniconda3/`；如需把 conda 环境放数据盘，配置 envs/pkgs 到 `/root/autodl-tmp/conda/...`。参考: [Miniconda](https://www.autodl.com/docs/miniconda/) |
| 端口 | 实例无独立公网 IP；6006/6008 有平台映射，其他端口用 SSH 隧道。参考: [开放端口](https://www.autodl.com/docs/port/) / [SSH隧道](https://www.autodl.com/docs/ssh_proxy/) |

不学习/不自动化: 租用实例、开关机、释放实例、Web 面板授权公网网盘。这些属于人工操作。

## §2 支持目标

| 类型 | 搜索路径 | 入口脚本 | Runner |
|---|---|---|---|
| factor | `factor/research/{user}/{name}/` | `exploration/factor.py` 或 `train.py` | `run_factor.py` + `run_backtest.py` |
| strategy | `strategy/research/{user}/{style}/{name}/` | `exploration/strategy.py` | `run_backtest.py` |

入口脚本: [[agent/skills/compute/autodl/scripts/pack.py|pack.py]] 自动检测目标类型、matrix/temp_matrix 依赖、GPU 依赖、round 目录和入口命令。对动态注册的多因子 `factor.py`，pack 会复用 `quant_core.factor.factor_class_registry.load_factor_classes()` 抽取真实 `dependencies/masks/post_processing`。代码包会包含目标目录、`quant_core/`、runner 脚本和 `data/` 管线源码；实际数据只按 manifest 中的 matrix/temp_matrix 清单同步。

## §3 前置硬门槛 — GPU 必要性

与 Featurize 一致。任何 pack/deploy/run 前必须验证:

1. 代码里存在 GPU 相关 import: `torch` / `cupy` / `tensorflow` / `jax` / `mlx`。
2. 瓶颈确实是 GPU 可加速计算，不是纯 pandas/numpy/scipy Python 循环。

```bash
.venv/bin/python3 agent/skills/compute/autodl/scripts/pack.py analyze {name}
```

若无 GPU 需求，ABORT 并建议本地多进程或 AutoDL CPU 多核实例，不要因为“耗时长”直接上 GPU。

## §4 多进程并行计划

deterministic 计算仍走 `quant_core.runtime.gpu_parallel`，入口为:

```bash
.venv/bin/python3 agent/skills/compute/autodl/scripts/gpu_parallel_plan.py \
  --tasks {task_count} \
  --gpu-total-mb {gpu_total_mb} \
  --per-process-mb {measured_or_estimated_mb} \
  --cpu-cores {cpu_cores}
```

执行规则:

- 先并行独立任务: seed / 子因子 / 可独立年份模型；不能并行有训练依赖的 warm-start 年份。
- 先做单进程 smoke 获取峰值显存，再计算 `max_parallel`。
- OOM 时降低 `--parallel`，不要改 SPEC 参数、训练窗口、batch 口径。
- `sync.py run/full/handoff --parallel N` 会在远端设置 `AQH_MAX_PARALLEL=N`，由目标训练脚本或任务队列消费；目标没有并行入口时，不要虚构并行。
- factor 默认入口会把 `AQH_MAX_PARALLEL` 传给 `run_factor.py --workers`，用于多因子按拓扑层的进程级并行。
- `--skip-temp-matrix-preflight` 只跳过 research-owned `build_temp_matrices.py` 的水位检查/重建；已有 temp_matrix 仍作为普通依赖读取，缺文件或缺日期会由 runner 报错。
- `--skip-existing-scores` 会把 `run_factor.py --skip-existing` 写入远端入口，用于 worker 调参、中断或 OOM 后续跑已完成的 score。

## §5 标准 Handoff 流程

用户提供 SSH 命令与密码后，执行:

```bash
# 首次连接: 密码从 stdin 读取并保存到 config/auto_compute.yaml#autodl (gitignored)
# 密码自动登录依赖本地 sshpass；无 sshpass 时先配置 AutoDL SSH 公钥免密
.venv/bin/python3 agent/skills/compute/autodl/scripts/sync.py status \
  --ssh "ssh -p PORT root@HOST" \
  --password-stdin

# 分析 + 打包
.venv/bin/python3 agent/skills/compute/autodl/scripts/pack.py analyze {name}
.venv/bin/python3 agent/skills/compute/autodl/scripts/pack.py pack {name} --include-cache

# 因子批量原始值 + 指定回测 universe
.venv/bin/python3 agent/skills/compute/autodl/scripts/pack.py pack {name} \
  --score-raw-only \
  --backtest-universe all_market \
  --skip-temp-matrix-preflight \
  --skip-existing-scores

# 一键执行: 打包 → deploy → setup → upload-cache → data-align → tmux/screen run → wait → collect
.venv/bin/python3 agent/skills/compute/autodl/scripts/sync.py handoff \
  --target {name} \
  --parallel {N}
```

如果训练很长，先启动远端守护，不等待:

```bash
.venv/bin/python3 agent/skills/compute/autodl/scripts/sync.py handoff \
  --target {name} \
  --parallel {N} \
  --no-wait

.venv/bin/python3 agent/skills/compute/autodl/scripts/sync.py status --target {name}
.venv/bin/python3 agent/skills/compute/autodl/scripts/sync.py collect --target {name}
```

## §6 远端目录纪律

```
/root/autodl-tmp/aqh/
├── code/                 # code.tar.gz 解压后的 AQH 代码
├── .data/matrix/         # matrix 数据，data-align 增量同步
├── .data/temp_matrix/    # research 临时矩阵，data-align 增量同步
├── envs/aqh-system-site/ # 持久 venv，优先继承系统 Python/PyTorch
├── results/{target}/     # run.sh 收集的结果
├── run_state/{target}/   # started_at / latest_log / done / exit_code
└── archive/
```

规则:

- 训练代码和高 IO 数据放 `/root/autodl-tmp/aqh`。
- 若 `/root/autodl-fs` 已挂载，结果会备份到 `/root/autodl-fs/aqh/results/{target}`。
- 关机后优先 `status/probe/collect`，不要重训；连续关机 15 天或用户主动释放/清除后才判定远端数据可能丢失。
- 任何清理远端状态前，必须列出将删除的目录和不可恢复影响。

## §7 数据上传/下载与网盘

### 7.1 直接 SSH 同步

```bash
.venv/bin/python3 agent/skills/compute/autodl/scripts/sync.py deploy --target {name}
.venv/bin/python3 agent/skills/compute/autodl/scripts/sync.py data-align --target {name}
.venv/bin/python3 agent/skills/compute/autodl/scripts/sync.py collect --target {name}
```

`data-align` 按 manifest 只同步缺失的 matrix/temp_matrix，使用 `rsync -L` 跟随打包 symlink。

### 7.2 公网网盘 / AutoDL 网盘

人工在 AutoPanel 授权并把大数据下载到实例后:

```bash
.venv/bin/python3 agent/skills/compute/autodl/scripts/sync.py netdisk-status

.venv/bin/python3 agent/skills/compute/autodl/scripts/sync.py stage-from-netdisk \
  --source /root/autodl-nas/{path_or_dir} \
  --dest .data/matrix
```

原则:

- `/root/autodl-nas`、公网网盘、`/root/autodl-fs` 只做中转/备份。
- 训练前把高 IO 数据 staging 到 `/root/autodl-tmp/aqh/.data/matrix` 或 `/root/autodl-tmp/aqh/.data/temp_matrix`。
- 小文件多时压缩或 rsync；不要逐文件 scp。

## §8 环境配置

`setup.sh` 自动:

1. 创建 `/root/autodl-tmp/aqh` 目录结构。
2. 检查 `/root/autodl-fs` / `/root/autodl-nas` 挂载。
3. 解压代码包。
4. 优先使用 `/root/miniconda3/bin/python`。
5. 若依赖缺失，创建 `/root/autodl-tmp/aqh/envs/aqh-system-site`，用 `--system-site-packages` 继承系统 PyTorch，只补 `pyarrow/scipy/pyyaml/loguru/matplotlib` 等小依赖。
6. 安装/复用 `tmux` 或 `screen`；失败时退化为 `nohup`。

禁止默认重装 PyTorch/CUDA；只有系统 Python 无可用 CUDA torch 且目标确实需要 torch 时，才允许按脚本 fallback 安装。

## §9 守护进程与状态判断

`run` 默认启动守护会话:

```bash
.venv/bin/python3 agent/skills/compute/autodl/scripts/sync.py run --target {name} --parallel {N}
```

状态:

```bash
.venv/bin/python3 agent/skills/compute/autodl/scripts/sync.py status --target {name}
```

完成判定以远端事实源为准:

- `run_state/{target}/done` + `exit_code`
- `results/{target}/`
- `code/{round_dir}/factors|strategies|checkpoints|logs`
- `/root/autodl-fs/aqh/results/{target}` 备份

run.sh 退出非 0 时，不直接判定白跑；先 collect 核心产物，再看日志定位收尾/报告错误。

## §10 ASK 触发点

- 未提供 SSH 或密码且没有免密配置。
- `pack analyze` 无 GPU 依赖。
- 需要改训练参数、窗口、batch、回测区间来绕过数据缺失。
- 目标没有并行入口但用户要求强行多进程。
- 需要人工初始化公网网盘/文件存储/开关机。
- 用户要求清理远端 `/root/autodl-tmp/aqh` 或 `/root/autodl-fs/aqh`。

## §11 关联资源

| 类型 | 资源 | 用途 |
|---|---|---|
| 脚本 | [[agent/skills/compute/autodl/scripts/pack.py\|pack.py]] | analyze + pack，生成 AutoDL 远端脚本 |
| 脚本 | [[agent/skills/compute/autodl/scripts/sync.py\|sync.py]] | deploy/setup/data-align/run/status/collect/handoff |
| 脚本 | [[agent/skills/compute/autodl/scripts/gpu_parallel_plan.py\|gpu_parallel_plan.py]] | GPU 多进程资源规划 |
| 配置 | `config/auto_compute.yaml#autodl` | SSH host/port/user/password，gitignored |
| 远端 | `/root/autodl-tmp/aqh/` | AutoDL 执行事实源 |
| 远端 | `/root/autodl-fs/aqh/results/` | 文件存储备份结果 |
