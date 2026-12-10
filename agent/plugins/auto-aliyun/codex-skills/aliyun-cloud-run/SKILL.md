---
name: aliyun-cloud-run
description: "阿里云研究任务上云执行编排入口。负责本地研究代码同步至 /lakebase/<user>/workspace/<project>/、云上 CPU 长跑作业与 GPU 冒烟/训练编排（调用 aliyun-access 与 aliyun-gpu-queue）、统一约束中间产物/日志/测试落 workspace/<project>/{tmp,logs,tests}/、计算结果落云上 workspace/<project>/{factor,strategy}/.../rounds/rN/ 以及轻量报告回拉本地。触发词：/auto-aliyun:aliyun-cloud-run、上云跑、上云冒烟、同步代码到阿里云、拉回云上结果。"
---

# auto-aliyun:aliyun-cloud-run

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/aliyun/aliyun-cloud-run/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/aliyun/aliyun-cloud-run/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
