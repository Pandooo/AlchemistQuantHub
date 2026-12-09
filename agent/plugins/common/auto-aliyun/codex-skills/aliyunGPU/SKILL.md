---
name: aliyunGPU
description: "阿里云 ACK GPU Pod 访问共享版。使用本人堡垒机账号和 MFA，经授权跳板机及 kubectl 在 nffund-pod-0 或 nffund-pod-1 的 openclip 容器执行命令、查看显卡、运行训练和查询任务。与 aliyunDB 共用本机长连接及并发 hub。用于用户明确要求访问阿里云 GPU、Blackwell、Pod、训练环境；不默认创建或重建资源，不含凭据。"
---

# auto-aliyun:aliyunGPU

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/aliyun/aliyunGPU/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/aliyun/aliyunGPU/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
