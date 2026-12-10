---
name: feature
description: "特征数据集与深度学习离线张量包（Features）标准化构建规则定义（短小命名 3 条硬底线 + _manifest.json 承载完整维度、全市场全历史最大化适用性、Wind 代码与数值契约、两阶段原子落盘、动态交集消费最佳实践）。本 skill 负责「怎么构建特征」的算法与结构规范；云上落盘路径与执行见 auto-aliyun 的 aliyun-data-build。触发词：/auto-data:feature、特征集构建、建 feature、离线特征包、张量包。插件：auto-data"
---

# auto-data:feature

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/data/feature/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/data/feature/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
