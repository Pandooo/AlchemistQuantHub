---
name: auto-compute
description: 标准深度学习构建技巧与第三方云 GPU 计算总控（2 skills：dl-train / featurize；原 autodl 已合并入 featurize 并卸载）。触发词：/auto-compute、深度学习构建、GPU 训练门禁、Featurize
argument-hint: "[dl-train | featurize] [target_name]"
allowed-tools: [Read, Glob, Grep, Bash, AskUserQuestion]
phase: forward
---

# /auto-compute — 深度学习标准与第三方云 GPU 总控

## §1 职责与路由

本插件收敛为 **2 个核心 Skill**（原 `autodl` 已卸载，其通用 SSH 远程调度与动态内存派发经验已并入 `featurize`）：

| 场景 | 路由 Skill | 核心职责 |
|---|---|---|
| 新建/审查深度学习训练器、特征打包、显存预算、断点续训、上云前本地门禁 | [[agent/skills/compute/dl-train/SKILL.md\|dl-train]] | **AQH 标准深度学习构建技巧总入口**（`check_trainer.py` + `gpu_budget.py`，阿里云与第三方云通用） |
| 第三方租卡 GPU（Featurize / 通用 SSH 云实例）打包、同步、远程守护与结果回收 | [[agent/skills/compute/featurize/SKILL.md\|featurize]] | 第三方云 GPU 批处理流水线（含原 AutoDL 通用 SSH 远程调度与多 worker 技巧） |

> **与 `auto-aliyun` 边界**：日常研究默认优先阿里云集群，堡垒机连接、Lakebase 数据与 `aqh-gpu` 整卡队列一律走 `/auto-aliyun`（[[agent/skills/aliyun/aliyun-cloud-run/SKILL.md|aliyun-cloud-run]] / [[agent/skills/aliyun/aliyun-gpu-queue/SKILL.md|aliyun-gpu-queue]]）；上阿里云 GPU 卡前仍须先通过本插件 `dl-train` 的两道本地门禁。

## §2 上云前硬门槛

1. **GPU 必要性**：代码中须含 `torch / cupy / tensorflow / jax / mlx` 且瓶颈确实为 GPU 可加速算子（纯 numpy/pandas 循环禁止占 GPU）。
2. **P14 本地两道门禁**（深度模型训练器必过）：
   ```bash
   .venv/bin/python3 agent/skills/compute/dl-train/scripts/check_trainer.py <train_script.py>
   .venv/bin/python3 agent/skills/compute/dl-train/scripts/gpu_budget.py <pack_dir/meta.json>
   ```

## §3 第三方云 GPU 快捷入口（`featurize`）

```bash
.venv/bin/python3 agent/skills/compute/featurize/scripts/pack.py analyze <name>
.venv/bin/python3 agent/skills/compute/featurize/scripts/pack.py pack <name>
.venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py full --ssh "ssh -p PORT user@HOST" --target <name> --step model
```

配置唯一来源：`config/auto_compute.yaml`（gitignored）。训练回收后交回 [[agent/skills/factor/backtest/SKILL.md|/auto-factor:backtest]] 或 [[agent/skills/strategy/backtest/SKILL.md|/auto-strategy:backtest]]。
