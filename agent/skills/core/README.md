# Agent skills: core

## 用途

core domain 下的 skill 集合 — quant_core 模块自身的三步飞轮 (improve / align / archive).

## skill 清单 (3 个, M2 完整实现)

| skill | 阶段 | 用途 | 入口 |
|-------|------|------|------|
| `improve` | forward | 改 quant_core 子模块代码 (不含 ops markdown) | `scripts/improve.py <sub>` |
| `align` | align | 改动后回归验证 (单测 / standard 契约 / cache 复算 / Public Interfaces) | `scripts/align.py --scope all` |
| `archive` | backward | bump version + 沉淀经验 + emit 结果对象 | `scripts/archive.py --bump <X>` |

## 路径约定

```
agent/skills/core/<skill>/
├── SKILL.md           入口文档
├── scripts/           Python 脚本入口
└── (无 templates)     core 不需模板
```

## 与 plugin 的关系

由 `agent/plugins/common/auto-quant-core/` 编排, 软链 `auto-quant-core/skills/<name>` → 本目录 `<name>/`.

## 三步飞轮闭环

```
improve (forward) ──→ align (align hard gate) ──→ archive (backward)
                              │
                              └─ FAIL → 回 improve 修
```

## 设计底线

- **泛化视角**: core 改动必须先抽象成横向平台能力, 不为单一因子、单一数据源或单一产物硬编码。
- **静默更新**: 新能力默认不改变旧调用方行为, 不让旧流程多算、多写、报错或重算无关产物。
- **向前兼容**: 旧 API、旧配置、旧产物路径继续可用；必要语义变化必须提供兼容层、deprecation 和版本 bump 提议。

## 与其他 domain 的边界

- **不重叠 `factor/ops`** — ops 公式 markdown 按 P8 作为公式文档评审, 不走本插件
- **不重叠 业务 factor / strategy** — 改 `factor/research/<>/factor.py` 走 `/auto-factor-replicate:construct`, 改 `strategy/research/<>/strategy.py` 走 `/auto-strategy-replicate:construct`
- **不重叠 数据接入** — 接入新数据源走 `/auto-data:<source>`

详见 agent/plugins/common/auto-quant-core/commands/quant_core.md.
