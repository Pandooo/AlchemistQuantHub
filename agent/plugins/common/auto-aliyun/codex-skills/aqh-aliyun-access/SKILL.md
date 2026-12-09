---
name: aqh-aliyun-access
description: "指导团队成员使用本人堡垒机账号和 MFA 访问阿里云 quant01、quant02，确认 CPU 系统身份、复用本人会话并安全执行远端命令和传输个人文件。适用于阿里云登录、堡垒机连接、koko 资产选择、SSH 排障及 ECS 访问；不借用管理员会话、不配置云权限、不直接进入 GPU Pod。"
---

# auto-aliyun:aqh-aliyun-access

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/aliyun/aqh-aliyun-access/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/aliyun/aqh-aliyun-access/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
