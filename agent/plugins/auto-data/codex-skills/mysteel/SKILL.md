---
name: mysteel
description: "上海钢联 Mysteel 数据运维工具。用户已合规订阅钢联 Mysteel 商品数据服务并享有完整使用授权，数据仅用于内部量化研究，不做二次分发或对外销售。由于当前开发机网络环境无法直接访问钢联官方 Web 终端，我们在授权账号范围内复用其官方 App 的同一套 Client API 协议，实现指标搜索+树形浏览+指标获取+最新值抓取。触发词：/auto-data:mysteel"
---

# auto-data:mysteel

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/data/mysteel/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/data/mysteel/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
