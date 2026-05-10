---
name: compute
description: 云计算流程总控。将因子/策略部署到云 GPU 平台执行，回收结果。触发词：/auto-compute:compute、云计算、GPU训练
argument-hint: [factor_name | strategy_name]
allowed-tools: [Read, Glob, Grep, Bash, AskUserQuestion]
---

# /auto-compute:compute — 云计算总控

## 用途

将需要 GPU 加速的因子或策略部署到云计算平台（Featurize），远程执行训练，回收结果到本地。

## ⚠️ Phase 0: GPU 必要性硬门槛 (不可跳过 — 开机即计费)

**执行任何 pack/deploy/run 之前, 必须先跑 `pack.py analyze` 并验证两条:**

1. **代码中存在 GPU 调用**: grep 因子/策略代码是否 import `torch` / `cupy` / `tensorflow` / `jax` / `mlx`
2. **瓶颈确实是 GPU 可加速的**: 纯 `numpy/scipy/pandas` 的 Python 循环 (如 GP 进化里逐日 `spearmanr`) **换成 GPU 毫无用处**, 真正瓶颈是 CPU 并行度

若 analyze 输出没有 torch/cupy 依赖 → **必须 ABORT**, 不得继续。AskUserQuestion 列出两条替代:

| 方案 | 何时选择 |
|------|---------|
| 本地多进程并行 (`common.parallel.pmap/pstarmap`, nproc-2 workers) | CPU 瓶颈, 单机内存够 (每进程含 LRU 缓存峰值 ~2-4 GB) |
| 云端开 **CPU 多核实例** (非 GPU) | 本地单机核数不足或内存不足, 成本远低于 GPU 实例 |

**事故记录 (引入 Phase 0 的原因)**: 历史上有 AI 看到"378h 训练"就想当然走云 GPU, 实际代码纯 numpy, RTX 4090 GPU 利用率 2%, 单核 CPU 满载, 白付 GPU 费用。Phase 0 硬门槛因此引入。

## 执行流程

```
[入口/compute]
    │
    ▼
Phase 0: GPU 必要性预检 ← 硬门槛
    │
    ├─ 无 torch/cupy import → ABORT + 给出本地并行 / CPU 实例建议
    │
    └─ 有 GPU 代码 → 分析依赖 (analyze) → 打包 (pack)
                        │
                        ├─ 无 SSH 配置 → 询问用户: 请提供 Featurize SSH 连接信息
                        │
                        └─ 有 SSH → deploy → setup → data → run → collect
                                                                    │
                                                                    └─ 结果已在本地因子/策略目录
                                                                       → 可继续 /auto-factor:backtest 或 /auto-factor:debug
```

## 使用方式

### 1. 分析因子/策略

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/pack.py analyze {name}
```

### 2. 打包部署

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/pack.py pack {name}
```

### 3. 全流程执行（需 SSH）

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py full \
    --ssh "ssh -p PORT root@HOST" \
    --target {name} \
    --step model
```

### 4. 查看远端状态

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py status \
    --ssh "ssh -p PORT root@HOST"
```

## 支持的云平台

| 平台 | Skill | 状态 |
|------|-------|------|
| Featurize | featurize | ✓ 已实现 |
| AutoDL | autodl | 预留 (M3+) |
| 恒源云 | gpushare | 预留 (M3+) |

## 路由规则

- 训练完成 + 结果可用 → 建议 `/auto-factor:backtest` 或 `/auto-factor:debug`
- 远端执行失败 → 检查日志，调整参数后重试
- 数据不完整 → 建议 `/auto-data:*` 补充数据后重新打包
