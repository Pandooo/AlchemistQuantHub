---
name: aqh-gpu-queue
description: "通过本人阿里云堡垒机账号登录 quant01 或 quant02，在个人 CPU 账号下使用 aqh-gpu 协作式整卡队列进行 GPU 环境检查、冒烟、训练和推理提交、日志查询、取消、交互调试及中断续训验证。适用于用户要求使用阿里云 GPU、Blackwell、GPU 训练、aqh-gpu 或整卡排队；研究任务不使用 root、kubectl exec、旧 GPU HTTP 执行入口或自行 nohup。供研究员内部共享，不包含凭据或管理员工具。"
---

# auto-aliyun:aqh-gpu-queue

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/aliyun/aqh-gpu-queue/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/aliyun/aqh-gpu-queue/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
