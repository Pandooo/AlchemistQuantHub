---
name: matrix
description: "源无关、独立自包含、可跨项目/跨人分发的标准矩阵化原子引擎 Skill。内置 9 个纯原子脚本（scripts/，零外部项目依赖、零数据源预设、包内全相对导入），可将任意来源数据（Excel/CSV/Parquet/JSON、任意数据库查询 DataFrame、API 响应或内存计算结果）一键转换为标准 PIT 矩阵并落盘至用户指定目录（阿里云环境落 /lakebase/<user>/private/matrix/），支持在 data/matrix/ 下编写零依赖 Class-Based 构建脚本并提供严格 PIT 只读读取方法。触发词：/auto-data:matrix、矩阵化、matrixify、构建/查询标准 matrix。插件：auto-data"
---

# auto-data:matrix

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/data/matrix/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/data/matrix/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
