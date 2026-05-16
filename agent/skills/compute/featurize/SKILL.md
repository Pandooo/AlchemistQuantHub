---
name: featurize
description: 云GPU计算工具 (Featurize 平台)。将因子/策略代码+数据打包、同步到 Featurize 云平台、远程执行、回收结果。触发词：/auto-compute:featurize、云计算、GPU训练
argument-hint: [name] [--step factors|model|backtest] [--ssh "ssh命令"]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
---

# /auto-compute:featurize — 云GPU计算 (Featurize 平台)

> **适用场景**: 因子/策略训练需要 GPU 加速（Transformer、LightGBM-GPU、Optuna 大搜索空间等），本地 CPU 无法在合理时间内完成。

> **核心原则: 开机就要能工作。** 一切数据准备、数据集上传、预解压验证都必须在开机前完成。开机=计费，开机后只做 deploy→run→collect。

## ⚠️ Phase 0: GPU 必要性硬门槛 (不可跳过)

**pack/deploy/run 任何一步之前, 必须验证两条, 任一不满足 → ABORT + 建议本地并行**:

1. **代码里有 GPU 调用**: grep 因子/策略代码 `import torch|cupy|tensorflow|jax|mlx` — 必须存在
2. **瓶颈是 GPU 可加速的**: 纯 `numpy/scipy/pandas` 的 Python 循环 (例如 GP 进化里逐日 `spearmanr`、pandas rolling) **不会因为上 GPU 变快**, 真正瓶颈是 CPU 并行度 — 必须直接排除

快速自检脚本:

```bash
TARGET_DIR="factor/research/{user}/{name}/exploration"   # 因子层
# 或 strategy/research/{user}/{name}/exploration          # 策略层 (M3+)
grep -rE "^import (torch|cupy|tensorflow|jax|mlx)|^from (torch|cupy|tensorflow|jax|mlx)" "$TARGET_DIR" | head -3
# 空输出 → 无 GPU 代码 → Phase 0 FAIL
```

Phase 0 FAIL 时使用 AskUserQuestion 列两条替代方案:

| 方案 | 何时选择 | 预估加速 |
|------|---------|---------|
| 本地多进程并行 (`common.parallel.pmap/pstarmap`, workers = nproc-2) | 单机核多 + 内存够 (峰值 ~2-4 GB / 进程) | ~nproc × |
| 云端 CPU 多核实例 (非 GPU) | 本地核数不足或内存不足, 比 GPU 便宜 50%+ | ~核数 × |

**事故记录 (引入 Phase 0 的原因)**: 历史曾有 AI 看到"378h 训练"就想当然走云 GPU, 实际代码纯 numpy, RTX 4090 利用率 2%, 单核 CPU 满载, 白付 GPU 费用。Phase 0 硬门槛因此引入。

Phase 0 通过才继续下方 Step 1-6。

## Featurize 平台要点

| 项目 | 说明 |
|------|------|
| 持久目录 | `/home/featurize/work/` — 实例关机后保留 |
| 临时目录 | 其他目录定期清理 |
| 数据集 | CLI 本地**直接上传目录**（`featurize dataset upload .cache/`，无需打包，无需开机）→ **用户在 Web 端手动触发预解压** → 实例内 `mount` 挂载，零磁盘占用，跨实例复用 |
| SSH | 从 Web 面板获取 SSH 命令（含 host:port + 密码），每次开机变化 |
| 存储 | 30GB 免费云盘；大数据必须用数据集功能 |

## 两阶段模型: 离线准备 → 在线执行

```
┌─────────────────────────────────────────────────────────────┐
│ 离线准备（不开机，不计费）                                    │
│                                                             │
│  1. 上传 .cache 数据集  → dataset_upload.py upload          │
│     → 通知用户去 Web 端手动触发预解压                        │
│  2. 等待预解压完成      → dataset_upload.py check --wait     │
│  3. 打包策略代码        → pack.py pack {name}               │
│                                                             │
│  全部完成后才允许开机                                         │
└─────────────────────────────────────────────────────────────┘
                        │ 用户开机，获取 SSH
                        ▼
┌─────────────────────────────────────────────────────────────┐
│ 在线执行（开机，计费中）                                      │
│                                                             │
│  4. deploy 代码 + setup 环境（含自动 mount 数据集）            │
│  5. run 执行策略                                            │
│  6. collect 回收结果                                        │
│                                                             │
│  完成后立即关机                                              │
└─────────────────────────────────────────────────────────────┘
```

## 离线准备阶段（不开机）

### Step 1: 上传 .cache 数据集

Featurize CLI 支持**直接上传目录**，无需手动打包 tar.gz（CLI 自动打包上传）：

```bash
# 直接上传 .cache 目录（推荐）
.venv/bin/python3 agent/skills/compute/featurize/scripts/dataset_upload.py upload

# 上传任意目录或文件
.venv/bin/python3 agent/skills/compute/featurize/scripts/dataset_upload.py upload --path /path/to/dir

# 预览大小（不上传）
.venv/bin/python3 agent/skills/compute/featurize/scripts/dataset_upload.py upload --dry-run

# 上传后不等待预解压（超大数据集，后台完成）
.venv/bin/python3 agent/skills/compute/featurize/scripts/dataset_upload.py upload --no-wait
```

脚本自动完成:
1. 调用 `featurize dataset upload .cache/`（CLI 自动压缩上传）
2. 从 CLI 输出中提取 dataset UUID
3. 注册到本地注册表 + 更新 `config/featurize.yaml` 中的 `dataset_uuid`（仅 .cache）

> **CLI 上传不自动触发预解压**: `featurize dataset upload` 不会触发云端预解压（`mountable_status` 保持在 0/2），需要**用户在 Featurize Web 端手动触发**。脚本上传完成后会提示用户去 Web 操作。
>
> **直接上传 vs tar.gz**: `<path>` 可以是**目录或压缩包**。直接传目录由 CLI 内部打包，省去本地 tar.gz 步骤。
>
> **dataset_uuid 纪律**: 仅上传 `.cache` 时自动更新 `featurize.yaml` 的 `dataset_uuid`。策略专属数据集的 UUID 记录在策略 `_metadata.json` 中。

### Step 2: 手动触发预解压 + 预检

**CLI 上传后必须手动触发云端预解压**（平台不会自动触发），然后等待完成才能开机：

1. **去 Featurize Web 端**：找到刚上传的数据集 → 点击"预解压"/"处理"按钮
2. **等待预解压完成**（`mountable_status=1`）：

```bash
# 轮询等待，直到 mountable_status=1
.venv/bin/python3 agent/skills/compute/featurize/scripts/dataset_upload.py check --wait
```

输出示例:
```
=== 数据集预检 ===
  dataset_uuid: e4048896-382d-4b8a-a9e4-548544e1d9b9
  mountable_status: 1 — 已预解压 ✅
  ✅ 可以开机! 开机后 setup.sh 自动 mount，零等待可用。
```

**只有看到 `✅ 可以开机!` 才允许用户开机。**

### 数据集管理（列表 / 删除 / 清理）

Featurize API 不支持枚举私有数据集，因此脚本维护本地注册表（`featurize.yaml` 的 `uploaded_datasets` 列表）。每次上传自动注册，list/cleanup 基于注册表 + 逐个 API 查询。

```bash
# 列出已知的所有数据集（注册表 + 远端状态查询）
.venv/bin/python3 agent/skills/compute/featurize/scripts/dataset_upload.py list

# 删除指定数据集（拒绝删除当前 .cache）
.venv/bin/python3 agent/skills/compute/featurize/scripts/dataset_upload.py delete <uuid> [<uuid>...]

# 清理: 删除除 .cache 外的所有注册数据集
.venv/bin/python3 agent/skills/compute/featurize/scripts/dataset_upload.py cleanup
```

> **安全机制**: delete/cleanup 拒绝删除当前 `dataset_uuid` 指向的 .cache 数据集。如确需删除，须先手动更新 `featurize.yaml`。

### Step 3: 打包策略代码

```bash
# 分析依赖
.venv/bin/python3 agent/skills/compute/featurize/scripts/pack.py analyze {strategy_name}

# 打包代码（不含数据，数据走数据集通道）
.venv/bin/python3 agent/skills/compute/featurize/scripts/pack.py pack {strategy_name}

# 含预计算缓存（中途 handoff）
.venv/bin/python3 agent/skills/compute/featurize/scripts/pack.py pack {strategy_name} --include-cache
```

产物:
```
.source/cloud_deploy/{strategy_name}/
├── manifest.json    # 打包清单
├── code.tar.gz      # 代码包（<10MB）
├── setup.sh         # 环境初始化（含数据集 mount 逻辑）
├── run.sh           # 执行入口
└── data/            # 数据符号链接（用于 data-align 增量同步）
```

### 离线准备检查清单

在用户开机前，AI 必须确认以下全部通过:

```
[x] .cache 数据集已上传 (dataset_uuid 已配置)
[x] Web 端已手动触发预解压，mountable_status=1 (--check 通过)
[x] 策略代码已打包 (code.tar.gz 存在)
[ ] → 可以开机
```

## 在线执行阶段（开机后）

用户从 Featurize 面板开机后，提供 SSH 命令和密码。

### Step 4: 部署 + 环境初始化

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py deploy \
    --ssh "ssh -p {port} {user}@{host}" \
    --strategy {strategy_name}

# 密码通过 AskUserQuestion 获取，自动保存到 featurize.yaml
```

deploy 自动完成:
1. 上传 code.tar.gz + setup.sh + run.sh
2. 远端执行 setup.sh:
   - `featurize dataset mount` → NFS 挂载 .cache（零磁盘占用，即时可用）
   - 自动检测目录结构（兼容目录上传和 tar.gz 上传两种数据集格式）
   - 安装 Python 依赖（幂等，已安装则跳过）

### Step 4.5: 数据对齐（可选，仅增量差异时需要）

如果 .cache 数据集上传后本地又有新数据，可增量同步差异:

```bash
# 预览
.venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py data-align \
    --strategy {strategy_name} --dry-run

# 执行
.venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py data-align \
    --strategy {strategy_name}
```

> **注意**: NFS mount 为只读。data-align 同步的是数据集之外的增量数据，写入远端本地磁盘。

### Step 5: 远程执行

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py run \
    --ssh "ssh -p {port} {user}@{host}" \
    --strategy {strategy_name} \
    [--step factors|model|backtest|train|predict]
```

### Step 6: 回收结果

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py collect \
    --ssh "ssh -p {port} {user}@{host}" \
    --strategy {strategy_name}
```

回收文件: 模型预测 (pred_*.parquet, signal_*.parquet)、训练日志 (train_log.json)、策略 _cache/ 产出物。

**回收完成 → 立即关机节省费用。**

## 一键 Handoff（auto-factor / auto-strategy 委托）

当 auto-factor / auto-strategy 流水线执行到计算密集步骤时，一键委托:

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py handoff \
    --target {name} \
    --step model
```

自动完成: 打包(含_cache) → deploy → setup(mount数据集) → 上传_cache → data-align → run → collect。

> 前提: .cache 数据集已上传且预解压完成（handoff 不负责上传数据集）。

## 配置文件

`config/featurize.yaml`（gitignored）:

```yaml
# API 凭证 (长期有效, 仅需获取一次)
api_token: "xxx"                  # 实例内: cat /etc/featurize_token.txt
user_id: "xxx"                    # 实例内: echo $FEATURIZE_USER_ID

# .cache 全局数据集 (dataset_upload.py 自动更新)
dataset_uuid: "e4048896-..."

# SSH 连接 (动态, 每次开机从面板获取, --ssh 参数自动更新)
ssh:
  host: "workspace.featurize.cn"
  port: 23562
  user: "featurize"
  password: "xxx"
```

**API 凭证获取**（仅需一次）:
1. 开任意 Featurize 实例
2. `cat /etc/featurize_token.txt` → `api_token`
3. `echo $FEATURIZE_USER_ID` → `user_id`

> **禁止修改 dataset_uuid 的场景**: 策略专属数据集（如 `gpu_package.tar.gz`）上传后，**不得**更新 `featurize.yaml` 中的 `dataset_uuid`。该字段专指 `.cache` 全局数据快照，策略专属数据集的 UUID 应记录在策略自身的元数据（如 `_metadata.json`）中。

## 远端目录结构

```
/home/featurize/work/aqh/
├── code/                  # 代码包解压
│   ├── quant_core/
│   ├── common/
│   ├── factor/research/{user}/{name}/   (或 strategy/research/...)
│   ├── config/
│   └── .data → ../.data   # symlink
├── .data → /tmp/data_nfs/...    # NFS mount symlink (零磁盘)
└── results/               # 产出物（collect 时拉回本地）
```

## 数据集 mount 机制

setup.sh 自动恢复 .cache 数据，按优先级:

| 优先级 | 方式 | 磁盘占用 | 速度 | 前提 |
|--------|------|---------|------|------|
| 1 | `mount` + symlink | **0** (NFS) | **即时** | 数据集已预解压 |
| 2 | `extract` | 1x | 中等 | 预解压未完成时回退 |
| 3 | `download` + 解压 | 2x | 慢 | 最后手段 |

setup.sh 自动检测数据集的目录结构:
- **目录上传** (`featurize dataset upload .cache/`): NFS 根下直接有 `gild/` `ifind/` 等
- **tar.gz 上传** (旧方式): NFS 根下有 `.cache/` 子目录

两种格式均自动识别并正确 symlink。

> **写入限制**: NFS mount 为只读。策略的 output/checkpoints 等写入目录不在 .cache 下，不受影响。

## Featurize CLI 数据集命令

Rust 版 CLI（`pip install featurize`）:

| 命令 | 说明 | 需要开机 |
|------|------|---------|
| `featurize dataset upload <path>` | 上传**目录或压缩包**为新数据集 | **否** |
| `featurize dataset mount <id> [path]` | NFS 只读挂载（零磁盘占用） | 是 |
| `featurize dataset extract <id> [dest]` | 流式解压（不存压缩包） | 是 |
| `featurize dataset download <id> [dest]` | 下载压缩包 | 是 |

关键: **upload 是唯一可在本地（不开机）执行的命令**。上传完成后平台**不会自动触发预解压**，需要**用户在 Web 端手动触发**，完成（`mountable_status=1`）后才可 `mount` 零等待使用。

## 数据集维护（每周自动刷新）

`config/settings.yaml` 中启用:

```yaml
gateway:
  cron_tasks:
    cache_refresh:
      enabled: true
      schedule: "30 0 * * *"    # 每天 00:30（脚本内部限定周日执行）
      notify_on_red: true
```

每周日凌晨: 上传 .cache 目录 → 更新 dataset_uuid → 等待预解压。

## 因子/策略适配清单

从 SPEC.md 和代码中自动提取:

| 字段 | 说明 | 示例 |
|------|------|------|
| `entry_script` | 入口脚本 | `factor/research/{user}/{name}/exploration/factor.py` |
| `steps` | 分步执行选项 | `["factors", "model", "backtest"]` |
| `data_deps` | .data/ 数据依赖 | `[".data/matrix/gild_cn_eq_stock_quote_1d_close.parquet"]` |
| `code_deps` | 代码模块依赖 | `["quant_core", "common"]` |
| `gpu_deps` | GPU Python 包 | `["torch>=2.6", "lightgbm>=4.6"]` |
| `cache_dir` | 预计算缓存 | `{paths.cache.factor}/{style}/{name}/` 或 `{paths.cache.strategy}/{style}/{name}/` |
| `result_files` | 回收文件模式 | `["score.parquet", "ic.parquet"]` |

## ASK 触发点

- **数据集上传完成后** → **必须** AskUserQuestion: "数据集 `{uuid}` 已上传完成。请前往 [Featurize 数据集页面](https://featurize.cn/datasets) 找到该数据集，点击**预解压**按钮触发云端处理。完成后回复我，我会用 `check --wait` 确认可以开机。"
- 数据集预检未通过 (mountable_status≠1) → AskUserQuestion: "数据集尚未预解压完成（当前 status={status}），请确认已在 Web 端触发预解压，或等待处理完成后告知我。"
- 用户未提供 SSH 连接信息 → AskUserQuestion: 请从 Featurize 面板复制 SSH 命令和密码
- 远端 GPU 显存不足 → AskUserQuestion: 建议减小 batch_size 或选择更大显存实例
- 因子/策略无 GPU 代码 → AskUserQuestion: 该任务无 GPU 需求，确认是否仍要云端执行？

## 注意事项

- **开机=计费**: 一切准备（上传/打包/预检）在开机前完成，开机后只做 deploy→run→collect
- **不修改因子/策略代码**: 通过环境变量和 settings.yaml 适配路径
- **幂等部署**: 重复 deploy 安全，仅更新变更的文件
- **SSH 动态性**: 每次开机端口/密码变化，`--ssh` 参数自动保存
