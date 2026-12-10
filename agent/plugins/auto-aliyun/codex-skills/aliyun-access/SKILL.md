---
name: aliyun-access
description: "阿里云堡垒机与 ECS 远端运维唯一连接入口（已合并原 aliyuncs 与 aqh-aliyun-access）。默认通过 `aqh_bastion.py connect --line 2` 全自动完成钥匙串 TOTP 过 MFA 并连接默认主机 `quant02`（172.16.0.209），支持 `keeper` 保活、`launch/jobs/signal` CPU 长跑托管、小包 `upload` 与 Bastionhost SFTP 大文件分流，同时保留跨平台 `access.py ecs/put` 入口。触发词：/auto-aliyun:aliyun-access、阿里云堡垒机、连机、quant02、上传代码。"
---

# auto-aliyun:aliyun-access

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/aliyun/aliyun-access/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/aliyun/aliyun-access/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
