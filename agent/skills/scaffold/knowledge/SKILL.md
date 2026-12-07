---
name: knowledge
description: 读写本机跨 Agent 共享个人知识库 (agent/knowledge/) — 检索历史踩坑/规则/运维参考，或沉淀新经验到 inbox。适用于所有项目与所有 Agent。
---

# 共享个人知识库 (agent/knowledge)

本机 Claude Code / Codex / Antigravity 共享同一份个人知识库，位于：
`/Volumes/panyue_ssd/Projects/AlchemistQuantHub/agent/knowledge/`

## 何时检索

遇到以下情况先查知识库：
- 开始不熟悉的模块、数据接入、云算力/SSH 运维、回测口径核对前
- 排查报错、CI 失败、环境/权限/依赖异常时
- 用户提到「之前踩过坑 / 之前约定过 / 记忆里」时

### 检索步骤 (渐进披露)

1. 先读总索引：`agent/knowledge/INDEX.md`
2. 关键词检索：`grep -rni "<关键词>" /Volumes/panyue_ssd/Projects/AlchemistQuantHub/agent/knowledge/{global,aqh,agents,other_projects}/`
3. 只读命中的具体 `.md` 文件，不要一次性加载全部目录。

## 何时写回

当对话中出现以下高价值信息时写回知识库：
- 用户明确纠正了做法或提出长期偏好 (`type: preference` 或 `rule`)
- 排障定位到隐蔽坑点、口径陷阱、环境约束 (`type: rule`)
- 确认了新的运维入口、服务地址、工具用法 (`type: reference`，**禁明文凭据**)
- 重要架构决策或长期项目基线 (`type: project`)

### 写回步骤

1. 先 `grep` 确认是否已有同类条目；如已有，在 frontmatter 增加 `updates: <existing-slug>`。
2. 写入 `/Volumes/panyue_ssd/Projects/AlchemistQuantHub/agent/knowledge/inbox/<agent>/<slug>.md`（`<agent>` 为 `claude` / `codex` / `antigravity`）。
3. 必须带完整 YAML frontmatter (`name`, `description`, `type`, `scope`, `status`, `priority`, `updated`, `tags`, `sources`)。
4. 运行校验与重建索引（整理发布后）：
   ```bash
   /Volumes/panyue_ssd/Projects/AlchemistQuantHub/.venv/bin/python3 \
     /Volumes/panyue_ssd/Projects/AlchemistQuantHub/agent/knowledge/scripts/kb_cli.py lint
   /Volumes/panyue_ssd/Projects/AlchemistQuantHub/.venv/bin/python3 \
     /Volumes/panyue_ssd/Projects/AlchemistQuantHub/agent/knowledge/scripts/kb_cli.py index
   ```
