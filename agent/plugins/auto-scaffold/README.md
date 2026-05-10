# Plugin: auto-scaffold

## 用途

全局脚手架 + 治理插件 — 路由用户意图到 3 个 skill (build/audit/evolve), 编排三步飞轮 (forward → align → backward)。

## 结构

```
auto-scaffold/
├── README.md             本文档
├── commands/scaffold.md  /scaffold 主入口指令 + 路由表
├── skills/               软链 → agent/skills/scaffold/{build,audit,evolve}/
└── marketplace.json      Claude/Codex 自动发现 (含 skills 清单 + quant_core 依赖)
```

## skill 清单 (3 个)

- `build` — 统一脚手架生成 (skill / plugin / factor 池条目 / strategy 池条目 / quant_core 子模块) — forward
- `audit` — 七项全局健康治理审计 (P11 独立性 / SKILL.md 全覆盖 / marketplace.json schema / 池索引 ↔ 目录 / matrix CATALOG ↔ 文件 / standard 包完整性 / cache 孤儿) — align
- `evolve` — 治理后处置 (派生索引重建 / 孤儿归档 / 经验沉淀) — backward

## 三步飞轮 (P7) skill 矩阵 (本插件)

| 阶段 | skill | 入口 |
|---|---|---|
| forward | build | `/auto-scaffold:build skill\|plugin\|factor\|strategy\|core <name>` |
| align | audit | `/auto-scaffold:audit --check all` |
| backward | evolve | `/auto-scaffold:evolve rebuild-index\|archive-orphans\|distill` |

## 与其他 plugin 的关系

- **任何 plugin 新增 skill** → 调 `/auto-scaffold:build skill --plugin auto-XXX`
- **factor/strategy spec skill** 检测需要新建池条目 → 回调 `/auto-scaffold:build factor` / `build strategy`
- **跨模块完整性巡检** → 调 `/auto-scaffold:audit`, 周期 cron 触发 (M3+ gateway)
- **派生索引漂移修复** → 调 `/auto-scaffold:evolve rebuild-index`

## 与 quant_core 的依赖

- `quant_core.data.adapter` (MatrixCatalog.rebuild — evolve 重建 matrix CATALOG)
- `quant_core.data.align` (audit — check_matrix 优先调)
- `quant_core.runtime` (RunRecord — evolve distill 联动落记录, M3+)

## 状态

- ✅ M2: 3 skill 完整 + 7 项 audit 检查 + 3 action evolve + build 5 种 target
- ⬜ M3+: 接入 gateway cron 周期巡检 + standard 孤儿归档语义补全
