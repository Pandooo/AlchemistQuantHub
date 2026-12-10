---
name: aliyun-submit
description: "阿里云成熟产物提交发布与增量更新总入口（已合并原 aqh-factor-update 与原 auto-data:factor-standard 更新职责，并扩展为全资产提交与维护）。仅在用户显式下达提交/发布/更新指令时执行，不嵌入 auto-factor / auto-strategy 研究主线。支持将定版研究脚本（factor/strategy/model）及共享标准数据（matrix/features/pools 的成品与构建脚本）打包至 /lakebase/panyue/submit/ 并执行官方离线校验，以及已提交/标准产物的水位检查与增量更新。触发词：/auto-aliyun:aliyun-submit、提交到 submit、发布因子、发布策略、发布标准数据、更新标准因子。"
---

# auto-aliyun:aliyun-submit

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/aliyun/aliyun-submit/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/aliyun/aliyun-submit/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
