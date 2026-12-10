---
name: aliyun-data-ops
description: "阿里云全域数据盘点总入口（涵盖 public 与 private 全层级、PolarDB 业务库与 public/data 原始区，替代原 auto-data-ops 子代理）。按「public 标准数据 → private 标准数据 → factors/strategies 产物 → PolarDB 与 public/data 原始资源」的固定顺序输出 HIT/PARTIAL/MISS 盘点表，并指引引用或路由至 aliyun-data-build 构建。触发词：/auto-aliyun:aliyun-data-ops、云上数据盘点、查云上有没有数据、盘点 Lakebase。"
---

# auto-aliyun:aliyun-data-ops

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/aliyun/aliyun-data-ops/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/aliyun/aliyun-data-ops/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
