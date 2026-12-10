---
name: aliyun-environment
description: "说明并核对 <project> 阿里云研究环境的 CPU/GPU 拓扑、Lakebase 公共与个人路径契约、运行环境初始化（CPU Python 3.13 与 GPU Pod 底座分离）以及 PolarFS 实战写盘纪律。适用于路径选择、目录权限核对、环境初始化、公共发布清单核查与权限排障。触发词：/auto-aliyun:aliyun-environment、Lakebase 目录、云上环境、环境初始化。"
---

# auto-aliyun:aliyun-environment

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/aliyun/aliyun-environment/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/aliyun/aliyun-environment/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
