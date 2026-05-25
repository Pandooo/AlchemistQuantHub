# Plugin: auto-scaffold

## 用途

全局治理插件 — 路由用户意图到 5 个 skill (plugin-build/audit/plugin-contract-audit/workflow-audit/evolve), 编排 plugin 构建、契约审计、工作流语义审计与治理后处置.

## 结构

```
auto-scaffold/
├── README.md             本文档
├── commands/scaffold.md  /scaffold 主入口指令 + 路由表
├── skills/               软链 → agent/skills/scaffold/{plugin-build,audit,plugin-contract-audit,workflow-audit,evolve}/
└── marketplace.json      Claude/Codex 自动发现 (含 skills 清单 + quant_core 依赖)
```

## skill 清单 (5 个)

- `plugin-build` — common/private plugin 骨架与文档契约生成指导 — forward
- `audit` — 七项全局健康治理审计 (P11 独立性 / SKILL.md 全覆盖 / marketplace.json schema / 池索引 ↔ 目录 / matrix CATALOG ↔ 文件 / standard 包完整性 / cache 孤儿) — align
- `plugin-contract-audit` — common/private plugin 确定性契约审计 — align
- `workflow-audit` — 14 维度插件工作流语义审计 — align
- `evolve` — 治理后处置 (派生索引重建 / 孤儿归档 / 经验沉淀) — backward

## 三步飞轮 (P7) skill 矩阵 (本插件)

| 阶段 | 入口 |
|---|---|
| forward | `/auto-scaffold:plugin-build --name <plugin> --tier common|private` 生成/指导 plugin 骨架 |
| align | `/auto-scaffold:audit --check all` + `/auto-scaffold:plugin-contract-audit --plugin <name>` + `/auto-scaffold:workflow-audit --plugin <name>` |
| backward | `/auto-scaffold:evolve rebuild-index\|archive-orphans\|distill` |

## 与其他 plugin 的关系

- **跨模块完整性巡检** → 调 `/auto-scaffold:audit`, 周期 cron 触发 (M3+ gateway)
- **插件契约审计** → 调 `/auto-scaffold:plugin-contract-audit --plugin auto-XXX`
- **插件工作流深度审计** → 调 `/auto-scaffold:workflow-audit --plugin auto-XXX`
- **派生索引漂移修复** → 调 `/auto-scaffold:evolve rebuild-index`

## 与 quant_core 的依赖

- `quant_core.data.adapter` (MatrixCatalog.rebuild — evolve 重建 matrix CATALOG)
- `quant_core.data.align` (audit — check_matrix 优先调)
- `quant_core.runtime` (结果对象 — evolve distill 联动落记录, M3+)

## 状态

- ✅ M2: 5 skill 完整 + 7 项 audit 检查 + common/private 契约审计 + 14 维度 workflow-audit + 3 action evolve
- ✅ 2026-05-25: 移除 `build` skill (零调用 + 与"手工编写 + sync"工作流脱节), forward 责权下放到开发者 + sync_agent_context.py
- ✅ 2026-05-25: 新增 `plugin-build` / `plugin-contract-audit`, 原 `plugin-audit` 改名为 `workflow-audit`
- ⬜ M3+: 接入 gateway cron 周期巡检 + standard 孤儿归档语义补全
