---
name: literature-arxiv
description: "arXiv 论文检索 / 查看 / 下载工具，把 arXiv 作为 auto-literature 的第三个清单来源接入。触发词：/auto-literature:literature-arxiv、arxiv、检索论文、找论文、下载论文、查 arxiv。当用户想从 arXiv 找量化/金融工程/机器学习相关论文、按关键词或分类检索、查看某篇 arxiv 论文摘要、或下载某个 arxiv id 的 PDF 时，使用本 skill；不要自己手写 arxiv 爬虫或绕过 catalog 直接 to_parquet。"
---

# auto-literature:literature-arxiv

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/literature/literature-arxiv/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/literature/literature-arxiv/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
