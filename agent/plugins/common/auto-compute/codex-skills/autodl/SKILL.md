---
name: autodl
description: "云GPU计算工具 (AutoDL 平台)。将 AQH 因子/策略代码+matrix/temp_matrix/cache 打包，经 SSH/密码连接 AutoDL，上传数据、配置环境、守护进程多进程训练并回收结果。触发词：/auto-compute:autodl、AutoDL、云计算、GPU训练、SSH接管"
---

# auto-compute:autodl

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/compute/autodl/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/compute/autodl/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
