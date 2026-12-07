---
name: dl-train
description: "量化研究深度学习训练方法（准备特征/标签包 → 数据常驻 GPU → 训练循环 → 逐轮中继与检查点 → 预测集成 → 多卡调度）。用于新写或审查 factor/strategy 研究目录下的 train_*.py、上云前自检、显存预算、多任务抢卡排程。触发词：/auto-compute:dl-train、神经网络训练、GPU 训练器、训练封装、显存预算、训练上云自检"
---

# auto-compute:dl-train

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/compute/dl-train/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/compute/dl-train/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
