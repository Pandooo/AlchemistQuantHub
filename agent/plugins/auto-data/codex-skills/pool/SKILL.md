---
name: pool
description: "股票池 / 研究域（Pools）标准化构建规则定义（短小命名 3 条硬底线与 Wind {code}、_manifest.json 承载完整维度、时间最大化、Wind 代码风格、原子落盘、PIT 成分回放与动态交集最佳实践）。本 skill 负责「怎么构建池」的业务与结构规范；云上落盘路径与执行见 auto-aliyun 的 aliyun-data-build。触发词：/auto-data:pool、股票池构建、建 pool、全 A 池、成分股池。插件：auto-data"
---

# auto-data:pool

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/data/pool/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/data/pool/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
