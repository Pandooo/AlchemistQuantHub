---
name: aliyuncs
description: "阿里云堡垒机 (Bastion Host) 远端运维工具。维持「MFA 登录堡垒机 → curses 资产菜单选机 → 云主机 shell → kubectl exec 进 GPU K8s Pod」的 4-hop 活会话, 跨多次工具调用持续收发 command/output。Lakebase 共享存储：代码、matrix/cache/产物写个人 overlay，raw 整体链接团队 公共 `/lakebase/data/raw`，远端计算。触发词： /auto-compute:aliyuncs、阿里云堡垒机、bastion、云子运维、aliyuncs、堡垒机连机、lakebase、 GPU Pod。当需要连接阿里云堡垒机后面的团队资产机做远端运维 (跑命令 / 上传代码 / 查环境 / 长跑调度 / GPU 训练), 或需要一个能跨工具调用保持交互式 SSH 会话的通道时, 使用本 skill; 不要自写 ssh 一次性命令 (堡垒机是 MFA + 交互菜单, 一次性 ssh 无法表达)。"
---

# auto-compute:aliyuncs

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/compute/aliyuncs/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/compute/aliyuncs/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
