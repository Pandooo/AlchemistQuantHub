---
name: aliyun-gpu-queue
description: "阿里云 `aqh-gpu` 协作式整卡队列操作与只读显卡巡检（已合并原 aqh-gpu-queue 与 aliyunGPU 只读巡检，彻底移除 kubectl exec 训练入口）。覆盖队列状态、冒烟、训练提交、日志查看、取消、交互调试与中断续训验证，衔接 auto-compute:dl-train 本地门禁。触发词：/auto-aliyun:aliyun-gpu-queue、aqh-gpu、GPU 队列、GPU 冒烟、GPU 训练。"
---

# auto-aliyun:aliyun-gpu-queue

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/aliyun/aliyun-gpu-queue/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/aliyun/aliyun-gpu-queue/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
