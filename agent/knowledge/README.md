# agent/knowledge — 本机个人共享知识库 (Shared Knowledge Base)

> 定位: 本机跨 Agent (Claude Code / Codex / Antigravity) 共享的**全局个人知识库**。
> 物理落点在 `agent/knowledge/`，所有内容目录已 `.gitignore`，**仅本机共享、不入团队 git**（仅本 README 与 `scripts/` 入版本管理）。

## 目录结构

```text
agent/knowledge/
├── README.md                # 本规范 (入 git)
├── scripts/kb_cli.py        # 确定性管理脚本: index / lint / audit / export (入 git)
├── INDEX.md                 # 自动生成总索引 (≤150 行, 不入 git)
├── global/                  # 跨项目个人偏好、通用工程/运维/排障规范
├── aqh/
│   ├── rules/               # AQH 长期规范、口径铁律、踩坑教训 (原 feedback)
│   ├── reference/           # AQH 运维入口、端点、工具索引 (原 reference)
│   └── projects/            # AQH 活跃架构/专项基线 (剔除过时进度后的长期事实)
├── agents/<subagent>/       # 专职 subagent 审计与运维经验
├── other_projects/<proj>/   # 其他项目 (AutoQuant / MyAgent / AlchemistAgent 等) 精炼知识
└── inbox/<agent>/           # 各 agent 新写入的待整理条目 (claude / codex / antigravity)
```

## 统一条目格式

```yaml
---
name: unique-kebab-slug
description: 一句话精准摘要 (进 INDEX.md 索引)
type: rule | reference | project | agent | preference
scope: global | aqh | project:<name> | agent:<subagent>
status: active | superseded | archived
priority: high | normal
updated: 2026-12-07
tags: [backtest, cost]
sources: [claude, codex, antigravity]
---

正文内容 (支持 [[wiki-link]])
```

## 读写纪律

1. **读**: 先看 `INDEX.md`，再按关键词 `grep -rn "关键词" agent/knowledge/`，按需读命中文件。
2. **写**: 新经验一律写入 `agent/knowledge/inbox/<agent>/<slug>.md`；写前先 `grep` 是否已有同类条目，有则注明 `updates: <slug>`。
3. **整理与重建索引**:
   ```bash
   .venv/bin/python3 agent/knowledge/scripts/kb_cli.py lint
   .venv/bin/python3 agent/knowledge/scripts/kb_cli.py index
   ```
4. **安全底线**: 禁止写入任何明文密码、API key、token、私钥 (`lint` 会自动拦截)。
