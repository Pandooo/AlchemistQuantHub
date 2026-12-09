---
name: aqh-environment
description: "说明并核对 AQH 阿里云研究环境的 CPU/GPU 拓扑、共享盘目录用途、个人与公共路径权限、公共数据快照和个人工作区使用方法。适用于现有环境介绍、文件夹权限、路径选择、公共数据消费、环境准备和权限不足排查；不修改权限、不迁移存量目录、不把规划能力当成已经上线。"
---

# auto-aliyun:aqh-environment

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/aliyun/aqh-environment/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/aliyun/aqh-environment/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
