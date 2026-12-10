---
name: dl-train
description: "GPU 深度学习量化建模工程规范（从零初始化训练体系 → 离线数据打包 → 显存预算与多卡策略 → 全 GPU 训练与原子断点续训 → 静态门禁与合成自测 → 队列提交与推理对账交付）。 适用于新建或审查深度学习训练脚本、规划单卡/多卡显存方案、执行上云前自检与排障兜底。 触发词：/auto-compute:dl-train、深度学习训练、GPU 训练器、显存预算、多卡分片、训练上云自检"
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
