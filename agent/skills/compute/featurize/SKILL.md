---
name: featurize
description: 云GPU计算工具 (Featurize 平台)。将因子/策略代码+数据打包、同步到 Featurize 云平台、远程执行、回收结果。触发词：/auto-compute:featurize、云计算、GPU训练
argument-hint: [name] [--ssh "ssh命令"]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
---

# /auto-compute:featurize — 云GPU计算 (Featurize 平台)

> **适用场景**: 因子/策略训练需要 GPU 加速（Transformer、LightGBM-GPU、Optuna 大搜索空间等），本地 CPU 无法在合理时间内完成。

> **核心原则: 开机就要能工作。** 一切数据准备、数据集上传、预解压验证都必须在开机前完成。开机=计费，开机后只做 deploy→run→collect。

## 支持的目标类型

| 类型 | 搜索路径 | 入口脚本 | Runner |
|------|---------|---------|--------|
| factor | `factor/research/{user}/{name}/` | `exploration/factor.py` | `run_pipeline.py` |
| strategy | `strategy/research/{user}/{style}/{name}/` | `exploration/strategy.py` | `run_backtest.py` |

pack.py 自动检测目标类型，无需手动指定。

## ⚠️ Phase 0: GPU 必要性硬门槛 (不可跳过)

**pack/deploy/run 任何一步之前, 必须验证两条, 任一不满足 → ABORT + 建议本地并行**:

1. **代码里有 GPU 调用**: grep `import torch|cupy|tensorflow|jax|mlx` — 必须存在
2. **瓶颈是 GPU 可加速的**: 纯 numpy/pandas 循环不会因 GPU 变快

快速自检:
```bash
TARGET_DIR="factor/research/{user}/{name}/exploration"   # 或 strategy/...
grep -rE "^import (torch|cupy|tensorflow|jax|mlx)|^from (torch|cupy|tensorflow|jax|mlx)" "$TARGET_DIR" | head -3
```

Phase 0 FAIL 时建议:
| 方案 | 何时选择 |
|------|---------|
| 本地多进程并行 (`common.parallel.pmap/pstarmap`) | 单机核多 + 内存够 |
| 云端 CPU 多核实例 (非 GPU) | 本地核数/内存不足 |

## 两阶段模型: 离线准备 → 在线执行

```
┌─────────────────────────────────────────────────────────────┐
│ 离线准备（不开机，不计费）                                    │
│                                                             │
│  1. 上传 .data 数据集  → dataset_upload.py upload           │
│     → 通知用户去 Web 端手动触发预解压                        │
│  2. 等待预解压完成      → dataset_upload.py check --wait     │
│  3. 打包代码            → pack.py pack {name}               │
│                                                             │
│  全部完成后才允许开机                                         │
└─────────────────────────────────────────────────────────────┘
                        │ 用户开机，获取 SSH
                        ▼
┌─────────────────────────────────────────────────────────────┐
│ 在线执行（开机，计费中）                                      │
│                                                             │
│  4. deploy 代码 + setup 环境（含自动 mount 数据集）            │
│  5. run 执行                                                │
│  6. collect 回收结果                                        │
│                                                             │
│  完成后立即关机                                              │
└─────────────────────────────────────────────────────────────┘
```

## 离线准备阶段

### Step 1: 上传 .data 数据集

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/dataset_upload.py upload
```

### Step 2: 预检 (手动触发预解压后)

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/dataset_upload.py check --wait
```

### Step 3: 打包代码

```bash
# 分析依赖
.venv/bin/python3 agent/skills/compute/featurize/scripts/pack.py analyze {name}

# 打包
.venv/bin/python3 agent/skills/compute/featurize/scripts/pack.py pack {name}

# 含预计算缓存 (中途 handoff)
.venv/bin/python3 agent/skills/compute/featurize/scripts/pack.py pack {name} --include-cache
```

产物:
```
{target_dir}/cloud_deploy/
├── manifest.json    # 打包清单 (含依赖分析、入口命令)
├── code.tar.gz      # 代码包 (<1 MB: quant_core + 目标代码 + runner 脚本)
├── setup.sh         # 环境初始化 (数据集 mount + pip install)
├── run.sh           # 执行入口 (自动适配 factor/strategy runner)
└── data/matrix/     # matrix 数据符号链接
```

**pack.py 自动检测:**
- 目标类型 (factor/strategy) 和用户
- GPU 依赖 (torch/lightgbm/etc.)
- Matrix 数据依赖 (从 `Dependency("name")` 和 `get_matrix("name")` 扫描)
- 入口命令 (factor → run_pipeline.py, strategy → run_backtest.py)
- 下一个 round 目录

## 在线执行阶段

### Step 4: 部署 + 初始化

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py deploy \
    --ssh "ssh -p {port} {user}@{host}" \
    --target {name}

.venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py setup \
    --ssh "ssh -p {port} {user}@{host}"
```

### Step 4.5: 数据对齐 (可选)

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py data-align \
    --target {name} [--dry-run]
```

### Step 5: 远程执行

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py run \
    --target {name}
```

### Step 6: 回收结果

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py collect \
    --target {name}
```

## 一键 Handoff

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py handoff \
    --target {name}
```

自动: 打包(含_cache) → deploy → setup(mount数据集) → upload-cache → data-align → run → collect。

## 远端目录结构

```
/home/featurize/work/aqh/
├── code/                      # code.tar.gz 解压
│   ├── quant_core/
│   ├── factor/research/...    # 或 strategy/research/...
│   ├── agent/skills/.../scripts/run_pipeline.py
│   ├── config/settings.yaml
│   └── .data → ../.data       # symlink
├── .data/
│   └── matrix/                # NFS mount 或 rsync 的 matrix 文件
└── results/                   # 产出物 (collect 时拉回本地)
```

## 配置文件

`config/featurize.yaml` (gitignored):
```yaml
api_token: "xxx"
user_id: "xxx"
dataset_uuid: "e4048896-..."
ssh:
  host: "workspace.featurize.cn"
  port: 23562
  user: "featurize"
  password: "xxx"
```

## ASK 触发点

- 数据集上传完成 → "请在 Web 端触发预解压"
- 预检未通过 → "数据集尚未预解压完成"
- 未提供 SSH → "请从 Featurize 面板复制 SSH 命令"
- 无 GPU 代码 → "该任务无 GPU 需求，确认是否仍要云端执行？"
