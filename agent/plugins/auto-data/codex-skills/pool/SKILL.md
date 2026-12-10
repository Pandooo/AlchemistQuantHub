---
name: pool
description: "源无关、独立自包含、可跨项目/跨人分发的标准股票池/研究域（Pool）原子构建与读取 Skill。内置 7 个纯原子脚本（scripts/，零外部项目依赖、零跨 skill 依赖、包内全相对导入），支持宽表掩码、长表成分及 PIT 进出区间 [entry_date, exit_date) 回放，脚本沉淀在 data/pool/，数据原子写入用户指定目标目录（阿里云环境落 /lakebase/<user>/private/pools/），并提供 PoolReader 与 load_universe_mask 动态交集读取方法。触发词：/auto-data:pool、股票池构建、建 pool、全 A 池、成分股池。插件：auto-data"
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
