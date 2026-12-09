---
name: aliyuncs
description: "阿里云堡垒机 (Bastion Host) 远端运维工具（双模式）。本机 macOS 默认走 `aqh_bastion.py connect` 一条命令全自动完成「钥匙串 TOTP 过 MFA → curses 资产菜单选跳板机 (quant01/quant02)」， 支持 `keeper` 后台保活、`io.lock` 并发串行、`launch/jobs/signal` 长跑托管与小包 `upload`/SFTP 分流； 同时保留跨平台共享包 `access.py ecs/put`（Windows/WSL/Linux/macOS 通用）。 触发词：/auto-aliyun:aliyuncs、阿里云堡垒机、bastion、云子运维、aliyuncs、堡垒机连机、quant01、quant02。"
---

# auto-aliyun:aliyuncs

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/aliyun/aliyuncs/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/aliyun/aliyuncs/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
