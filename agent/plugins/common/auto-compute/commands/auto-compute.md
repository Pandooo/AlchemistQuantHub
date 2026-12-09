---
name: auto-compute
description: 云计算流程总控。将因子/策略部署到云 GPU 平台执行，回收结果。触发词：/auto-compute、云计算、GPU训练
argument-hint: [factor_name | strategy_name]
allowed-tools: [Read, Glob, Grep, Bash, AskUserQuestion]
# ── 流程编排 ──
phase: forward
depends-on:
  - "factor/construct 完成 + 因子代码含 GPU 调用 (target=factor 时)"
  - "strategy/construct 完成 + 策略代码含 GPU 调用 (target=strategy 时)"
  - "目标云平台 SSH 信息可获取 (Featurize/AutoDL 开机后)"
produces:
  - "本 command 仅编排, 实际产物由 [[agent/skills/compute/featurize/SKILL.md|featurize]] 或 [[agent/skills/compute/autodl/SKILL.md|autodl]] skill 产出 (cloud_deploy/ + rounds/r{N}/ 训练产物)"
---

# /auto-compute — 云计算总控

## §1 用途

将需要 GPU 加速的因子或策略部署到云计算平台 ([[agent/skills/compute/featurize/SKILL.md|featurize]] / [[agent/skills/compute/autodl/SKILL.md|autodl]])，远程执行训练，回收结果到本地。本 command 仅做编排和门槛检查，实际打包/部署/执行/回收委托给平台对应 skill。

## §2 前置硬门槛 — GPU 必要性 (不可跳过 — 开机即计费)

执行任何 pack/deploy/run 之前, 必须先跑 [[agent/skills/compute/featurize/scripts/pack.py|pack.py]] `analyze` 并验证两条:

1. **代码中存在 GPU 调用**: grep 因子/策略代码是否 import `torch` / `cupy` / `tensorflow` / `jax` / `mlx`
2. **瓶颈确实是 GPU 可加速的**: 纯 `numpy/scipy/pandas` 的 Python 循环 (如 GP 进化里逐日 `spearmanr`) **换成 GPU 毫无用处**, 真正瓶颈是 CPU 并行度

若 analyze 输出没有 torch/cupy 依赖 → **必须 ABORT**, 不得继续。AskUserQuestion 列出两条替代:

| 方案 | 何时选择 |
|------|---------|
| 本地多进程并行 (`concurrent.futures.ProcessPoolExecutor`, nproc-2 workers) | CPU 瓶颈, 单机内存够 (每进程含 LRU 缓存峰值 ~2-4 GB) |
| 云端开 **CPU 多核实例** (非 GPU) | 本地单机核数不足或内存不足, 成本远低于 GPU 实例 |

> **事故记录 (引入本门槛的原因)**: 历史上有 AI 看到"378h 训练"就想当然走云 GPU, 实际代码纯 numpy, RTX 4090 GPU 利用率 2%, 单核 CPU 满载, 白付 GPU 费用。本硬门槛因此引入。

详细分级原则与 GPU 并行资源规划见 [[agent/skills/compute/featurize/SKILL.md|featurize SKILL]] §2 / §3 或 [[agent/skills/compute/autodl/SKILL.md|autodl SKILL]] §3 / §4。

## §3 执行流程

```
[入口/compute]
    │
    ▼
§2 前置硬门槛: GPU 必要性预检
    │
    ├─ 无 torch/cupy import → ABORT + 给出本地并行 / CPU 实例建议
    │
    └─ 有 GPU 代码 → 分析依赖 (analyze) → 打包 (pack)
                        │
                        ├─ 无 SSH 配置 → 询问用户: 请提供目标平台 SSH 连接信息
                        │
                        └─ 有 SSH → deploy → setup → data → run → collect
                                                                    │
                                                                    └─ 结果已在本地因子/策略目录
                                                                       → 可继续 [[agent/skills/factor/backtest/SKILL.md|/auto-factor-replicate:backtest]]
```

## §4 使用方式

### 4.1 分析因子/策略 (Phase 0 门槛检查)

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/pack.py analyze {name}
```

### 4.2 打包

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/pack.py pack {name}
```

### 4.3 全流程执行 (需 SSH)

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py full \
    --ssh "ssh -p PORT root@HOST" \
    --target {name} \
    --step model
```

### 4.4 AutoDL 全流程执行 (需 SSH + 密码或免密)

```bash
.venv/bin/python3 agent/skills/compute/autodl/scripts/pack.py analyze {name}
.venv/bin/python3 agent/skills/compute/autodl/scripts/pack.py pack {name} --include-cache

.venv/bin/python3 agent/skills/compute/autodl/scripts/sync.py handoff \
    --ssh "ssh -p PORT root@HOST" \
    --password-stdin \
    --target {name} \
    --parallel {N}
```

### 4.5 查看远端状态

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py status \
    --ssh "ssh -p PORT root@HOST"

.venv/bin/python3 agent/skills/compute/autodl/scripts/sync.py status \
    --ssh "ssh -p PORT root@HOST" \
    --target {name}
```

## §5 支持的云平台

| 平台 | Skill | 用途 | 状态 |
|------|-------|------|------|
| Featurize | [[agent/skills/compute/featurize/SKILL.md\|featurize]] | GPU 训练批处理 | ✓ 已实现 |
| AutoDL | [[agent/skills/compute/autodl/SKILL.md\|autodl]] | GPU 训练批处理 | ✓ 已实现 |
| 阿里云（ECS / GPU 队列 / PolarDB） | [[agent/plugins/common/auto-aliyun/README.md\|auto-aliyun]] | 已独立封装为 `auto-aliyun` 插件（8 skills，含 `aliyuncs` 与 `aqh-gpu-queue`） | ✓ 已迁至 auto-aliyun |
| 恒源云 | gpushare | GPU 训练批处理 | 预留 (M3+) |

> **本 command (auto-compute) 只管第三方云 GPU 打包流水线** (Featurize/AutoDL) 及通用深度学习训练门禁 (`dl-train`); 阿里云堡垒机、Lakebase 环境、aqh-gpu 整卡队列与 PolarDB 查询请直接走 `/auto-aliyun`（[[agent/skills/aliyun/aliyuncs/SKILL.md\|aliyuncs]] / [[agent/skills/aliyun/aqh-gpu-queue/SKILL.md\|aqh-gpu-queue]]），不经本 Featurize/AutoDL 打包流水线。

## §6 统一配置

`config/auto_compute.yaml` 是**唯一**配置源 (2026-09-18 起旧的 `featurize.yaml` / `autodl.yaml` / `featurize_ssh.yaml` 兼容读取已删除):

```yaml
featurize:
  api_token: "xxx"
  user_id: "xxx"
  dataset_uuid: "xxx"
  ssh:
    host: "workspace.featurize.cn"
    port: 23562
    user: "featurize"
    password: "xxx"

autodl:
  remote_base: "/root/autodl-tmp/aqh"
  fs_base: "/root/autodl-fs/aqh"
  ssh:
    host: "connect.region.autodl.example"
    port: 12345
    user: "root"
    password: "xxx"
```

## §7 路由规则

| 触发条件 | 下一步 |
|---------|--------|
| 训练完成 + 结果可用 | 建议 [[agent/skills/factor/backtest/SKILL.md\|/auto-factor-replicate:backtest]] |
| 远端执行失败 | 检查日志，调整参数后重试 |
| 数据不完整 | 建议 [[agent/skills/data/matrix/SKILL.md\|/auto-data:matrix]] (或对应数据源 skill) 补充数据后重新打包 |

## §8 关联资源

| 类型 | 资源 | 用途 |
|------|------|------|
| skill (主体实现) | [[agent/skills/compute/featurize/SKILL.md\|featurize]] | Featurize 平台完整打包/部署/执行/回收 (§1 / §3 / §4) |
| skill (主体实现) | [[agent/skills/compute/autodl/SKILL.md\|autodl]] | AutoDL 平台 SSH 接管、网盘/文件存储、守护训练、回收 (§1 / §3 / §4) |
| 脚本 | [[agent/skills/compute/featurize/scripts/pack.py\|pack.py]] | analyze (Phase 0 检查) + pack (打包) (§2 / §4.1 / §4.2) |
| 脚本 | [[agent/skills/compute/featurize/scripts/sync.py\|sync.py]] | full (全流程) + status (远端状态) (§4.3 / §4.4) |
| 脚本 | [[agent/skills/compute/autodl/scripts/pack.py\|autodl pack.py]] | AutoDL analyze + pack |
| 脚本 | [[agent/skills/compute/autodl/scripts/sync.py\|autodl sync.py]] | AutoDL handoff/status/collect/netdisk |
| skill (下游) | [[agent/skills/factor/backtest/SKILL.md\|/auto-factor-replicate:backtest]] | 训练完成后回测路由 (§3 / §6) |
| skill (上游补数) | [[agent/skills/data/matrix/SKILL.md\|/auto-data:matrix]] | 数据不完整时补 matrix (§6) |
| Python 工具 | `concurrent.futures.ProcessPoolExecutor` | Phase 0 ABORT 时本地多进程备选 (§2) |
| 配置文件 | `config/auto_compute.yaml#featurize` | api_token / dataset_uuid / ssh (gitignored) |
| 配置文件 | `config/auto_compute.yaml#autodl` | ssh host/port/user/password (gitignored) |
| 派生产物 | `<target>/cloud_deploy/` + `rounds/r{N}/` | 实际由 [[agent/skills/compute/featurize/SKILL.md\|featurize]] §11 列出 |
