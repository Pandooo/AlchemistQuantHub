# Plugin: auto-scaffold

## 用途

全局治理插件 — 路由用户意图到 3 个 skill (audit/plugin-audit/evolve), 编排治理闭环 (align + backward). 新建对象 (skill/plugin/factor/strategy/quant_core 子模块) 由开发者**手工编写 + `bin/sync_agent_context.py` 派生注册**, 不再由本插件 forward 生成.

## 结构

```
auto-scaffold/
├── README.md             本文档
├── commands/scaffold.md  /scaffold 主入口指令 + 路由表
├── skills/               软链 → agent/skills/scaffold/{audit,plugin-audit,evolve}/
└── marketplace.json      Claude/Codex 自动发现 (含 skills 清单 + quant_core 依赖)
```

## skill 清单 (3 个)

- `audit` — 七项全局健康治理审计 (P11 独立性 / SKILL.md 全覆盖 / marketplace.json schema / 池索引 ↔ 目录 / matrix CATALOG ↔ 文件 / standard 包完整性 / cache 孤儿) — align
- `plugin-audit` — 14 维度插件工作流审计 — align
- `evolve` — 治理后处置 (派生索引重建 / 孤儿归档 / 经验沉淀) — backward

## 三步飞轮 (P7) skill 矩阵 (本插件)

| 阶段 | 入口 |
|---|---|
| forward | **不在本插件内** — 开发者手工编写新对象 (SKILL.md / marketplace.json / SPEC.md 等), 然后跑 `bin/sync_agent_context.py` 重建 Claude/Codex 派生面 |
| align | `/auto-scaffold:audit --check all` + `/auto-scaffold:plugin-audit --plugin <name>` |
| backward | `/auto-scaffold:evolve rebuild-index\|archive-orphans\|distill` |

## 与其他 plugin 的关系

- **跨模块完整性巡检** → 调 `/auto-scaffold:audit`, 周期 cron 触发 (M3+ gateway)
- **插件工作流深度审计** → 调 `/auto-scaffold:plugin-audit --plugin auto-XXX`
- **派生索引漂移修复** → 调 `/auto-scaffold:evolve rebuild-index`

## 与 quant_core 的依赖

- `quant_core.data.adapter` (MatrixCatalog.rebuild — evolve 重建 matrix CATALOG)
- `quant_core.data.align` (audit — check_matrix 优先调)
- `quant_core.runtime` (结果对象 — evolve distill 联动落记录, M3+)

## 状态

- ✅ M2: 3 skill 完整 + 7 项 audit 检查 + 14 维度 plugin-audit + 3 action evolve
- ✅ 2026-05-25: 移除 `build` skill (零调用 + 与"手工编写 + sync"工作流脱节), forward 责权下放到开发者 + sync_agent_context.py
- ⬜ M3+: 接入 gateway cron 周期巡检 + standard 孤儿归档语义补全