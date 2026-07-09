---
name: gangtise-file
description: "在 Gangtise 文件中心按不同文档类型（报告、公告、纪要等）检索，返回文件 ID 以及关键元数据/摘要，并提供按类型与 ID 下载完整文件的辅助。当你需要在“找哪些文件（先定位）”的阶段进行定位/筛选，并可能进一步下载核验时，务必使用本技能。检索结果基于系统匹配与字段归纳，强调专业性、准确性与覆盖全面；如需深入阅读与引用具体论点/段落内容，再优先选择 `gangtise-kb`。"
---

# auto-data:gangtise-file

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/data/gangtise-file/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/data/gangtise-file/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
