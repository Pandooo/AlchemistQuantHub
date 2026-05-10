# Agent skills: scaffold

## 用途

scaffold domain 下的 skill 集合 — 全局脚手架 + 治理. 详见各 skill 子目录的 SKILL.md.

## skill 清单 (3 个, M2 完整实现)

| skill | 阶段 | 用途 | 入口 |
|-------|------|------|------|
| `build` | forward | 统一脚手架生成 (skill/plugin/factor/strategy/core) | `scripts/build.py` |
| `audit` | align | 七项全局健康治理审计 | `scripts/audit.py --check all` |
| `evolve` | backward | 派生索引重建 + 孤儿归档 + 经验沉淀 | `scripts/evolve.py <action>` |

## 路径约定

```
agent/skills/scaffold/<skill>/
├── SKILL.md           入口文档
├── scripts/           Python 脚本入口
└── templates/         (build 专用) 模板池
```

## 与 plugin 的关系

由 `agent/plugins/auto-scaffold/` 编排, 软链 `auto-scaffold/skills/<name>` → 本目录 `<name>/`.

## 三步飞轮闭环

```
build (forward) ──→ audit (align) ──→ evolve (backward) ──→ 经验沉淀回流
```

详见 agent/plugins/auto-scaffold/commands/scaffold.md.
