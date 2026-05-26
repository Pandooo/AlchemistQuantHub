# Agent skills: scaffold

## 用途

scaffold domain 下的 skill 集合 — plugin 构建 + 全局脚手架 + 治理. 详见各 skill 子目录的 SKILL.md.

## skill 清单 (5 个, M2 完整实现)

| skill | 阶段 | 用途 | 入口 |
|-------|------|------|------|
| `plugin-build` | forward | common/private plugin 骨架与契约模板 | `SKILL.md` |
| `audit` | align | 七项全局健康治理审计 | `scripts/audit.py --check all` |
| `plugin-contract-audit` | align | common/private plugin 确定性契约审计 | `scripts/audit_contract.py --plugin <name>` |
| `workflow-audit` | align | 14 维度插件工作流语义审计 | `SKILL.md` |
| `evolve` | backward | 派生索引重建 + 孤儿归档 + 经验沉淀 | `scripts/evolve.py <action>` |

## 路径约定

```
agent/skills/scaffold/<skill>/
├── SKILL.md           入口文档
├── scripts/           Python 脚本入口
└── templates/         (build 专用) 模板池
```

## 与 plugin 的关系

由 `agent/plugins/common/auto-scaffold/` 编排, 软链 `auto-scaffold/skills/<name>` → 本目录 `<name>/`.

## 三步飞轮闭环

```
plugin-build (forward) ──→ audit + plugin-contract-audit + workflow-audit (align) ──→ evolve (backward) ──→ 经验沉淀回流
```

详见 agent/plugins/common/auto-scaffold/commands/scaffold.md.
