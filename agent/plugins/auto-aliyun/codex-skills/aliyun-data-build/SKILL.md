---
name: aliyun-data-build
description: "阿里云个人标准数据构建与落地执行入口。云上已废弃 private/raw/ 目录：原始数据直接从 PolarDB 只读库或 /lakebase/public/data/（及 public/raw/）读取，直接构建落盘至 /lakebase/panyue/private/{matrix,pools,features}/。本 skill 负责云上落地路径、版本写盘与 PolarFS 纪律；具体构建规范双向互链 auto-data 的 matrix / pool / feature skill。触发词：/auto-aliyun:aliyun-data-build、云上建 matrix、云上建 pool、云上建 feature、PolarDB 构建标准数据。"
---

# auto-aliyun:aliyun-data-build

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/aliyun/aliyun-data-build/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/aliyun/aliyun-data-build/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
