---
name: scaffold
description: 全局治理总入口. 路由到 audit / plugin-audit (align) / evolve (backward). 新建对象由开发者手工编写 + bin/sync_agent_context.py 派生注册, 不再走插件 forward. 触发词：/scaffold、全局审计、插件审计、索引重建、孤儿清理
argument-hint: [<subcommand> args...]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
---

# /scaffold — auto-scaffold 主入口

## 用途

全局治理的统一入口, 路由到 3 个 skill (audit / plugin-audit / evolve), 编排治理闭环 (align + backward).

新建对象 (skill / plugin / factor 池条目 / strategy 池条目 / quant_core 子模块) 由开发者**手工编写 + `bin/sync_agent_context.py`** 完成 — 不再走插件 forward (旧 `build` skill 已于 2026-05-25 移除, 实际工程从未通过它创建任何对象).

## 触发

```
/scaffold <subcommand> [args...]
/auto-scaffold:<skill_name> [args...]    # 直接路由到 skill
```

## skill 路由表

### forward — 不在本插件 (开发者手工)

新建对象走标准工程流程:

| 类型 | 落地步骤 |
|---|---|
| skill | (1) 手工建 `agent/skills/<domain>/<name>/SKILL.md + scripts/ + templates/`; (2) 把 `<name>` 加到挂载 plugin 的 `marketplace.json#skills`; (3) 跑 `.venv/bin/python3 bin/sync_agent_context.py` 重建 Claude/Codex 派生面 (软链 + codex wrapper + 顶层 marketplace) |
| plugin | (1) 手工建 `agent/plugins/auto-<stem>/{README.md, marketplace.json, commands/<stem>.md, .codex-plugin/plugin.json}`; (2) 同 sync 重建 |
| factor 池条目 | 手工建 `factor/research/<user>/<name>/SPEC.md + exploration/ + rounds/` (FactorRegistry 扫盘发现, 无需注册) |
| strategy 池条目 | 手工建 `strategy/research/<user>/<cat>/<name>/SPEC.md + exploration/ + rounds/` |
| quant_core 子模块 | 手工建 `quant_core/<sub>/__init__.py + README.md + tests/` |

建完后**必须**路由到 `/auto-scaffold:audit` 校验完整性.

### align — audit (基础设施审计)

| 入口 | 用途 | 报告 |
|---|---|---|
| `/auto-scaffold:audit --check all` | 七项全部检查 | `.platform/scaffold_reports/audit__YYYY-MM-DD.{json,md}` |
| `/auto-scaffold:audit --check p11` | 仅 P11 独立性 | 同上 |
| `/auto-scaffold:audit --check skills` | SKILL.md 全覆盖 + frontmatter | 同上 |
| `/auto-scaffold:audit --check marketplace` | marketplace.json schema | 同上 |
| `/auto-scaffold:audit --check pool` | factor/strategy 池索引 ↔ 目录 | 同上 |
| `/auto-scaffold:audit --check matrix` | matrix CATALOG ↔ 文件 + .md 4 节 | 同上 |
| `/auto-scaffold:audit --check standard` | standard 包完整性 + sha256 | 同上 |
| `/auto-scaffold:audit --check cache` | cache 孤儿 | 同上 |
| `/auto-scaffold:audit --check all --strict` | 严格模式 (FAIL 退出 1, CI 用) | 同上 |

### align — plugin-audit (插件工作流审计)

| 入口 | 用途 | 报告 |
|---|---|---|
| `/auto-scaffold:plugin-audit --plugin <name>` | 14 维度工作流审计 (quant_core 耦合 / 脚本扩展 / 语义冲突 / 飞轮覆盖 / 经验闭环 / 门控协议 / 产物链 / 跨 plugin 边界 / 成熟度等) | `logs/plugin_audit_report/<plugin>_audit_<date>.html` |
| `/auto-scaffold:plugin-audit --plugin <name> --baseline auto-factor` | 指定基线对比 | 同上 |
| `/auto-scaffold:plugin-audit --plugin <name> --open-dims D1,D3,D9` | 仅展开指定维度 | 同上 |

### backward — evolve (处置)

| 入口 | 用途 | 落地 |
|---|---|---|
| `/auto-scaffold:evolve rebuild-index --target all` | 重建所有派生索引 | `_path_index.yaml` / `catalog.yaml` / `CATALOG.md` |
| `/auto-scaffold:evolve archive-orphans --target cache` | 孤儿归档 | `.data/archive/orphans/` |
| `/auto-scaffold:evolve distill --topic <t>` | 经验沉淀 | `.data/experience/scaffold/<t>__YYYY-MM-DD.md` |

## 三步飞轮 (P7) — 完整链路

```
[forward]  (开发者负责, 不在本插件)
  1. 手工建 agent/skills/<domain>/<name>/ 或 agent/plugins/auto-<stem>/ 等
  2. 更新挂载 plugin 的 marketplace.json#skills
  3. 跑 .venv/bin/python3 bin/sync_agent_context.py 重建派生面
  4. 路由 → /auto-scaffold:audit --check skills 校验

[align]
  5. /auto-scaffold:audit --check all (基础设施审计: 周期巡检 / pre-merge / 新建后)
  6. /auto-scaffold:plugin-audit --plugin <name> (工作流审计: plugin 里程碑 / 用户触发)
  7. 报告落 .platform/scaffold_reports/ (audit) 或 logs/plugin_audit_report/ (plugin-audit)
  8. 有 FAIL 项 → AskUserQuestion: 修复 / 路由 evolve / 加白名单

[backward]
  9.  /auto-scaffold:evolve rebuild-index (派生漂移)
  10. /auto-scaffold:evolve archive-orphans (孤儿归档)
  11. /auto-scaffold:evolve distill (经验沉淀, 写 .data/experience/scaffold/)
```

## subcommand 别名 (常用)

| 别名 | 等价 |
|---|---|
| `/scaffold audit` | `/auto-scaffold:audit --check all` |
| `/scaffold plugin-audit <plugin>` | `/auto-scaffold:plugin-audit --plugin <plugin>` |
| `/scaffold rebuild` | `/auto-scaffold:evolve rebuild-index --target all` |
| `/scaffold cleanup` | `/auto-scaffold:evolve archive-orphans --target cache` |

## 与其他 plugin 的协同

- **跨模块完整性巡检** → 调 `/auto-scaffold:audit`, 周期 cron 触发 (M3+ gateway)
- **某 plugin 重大改动后** → 调 `/auto-scaffold:plugin-audit --plugin <name>` 做 14 维度深审
- **派生索引漂移修复** → 调 `/auto-scaffold:evolve rebuild-index`
- **pre-merge git hook** (M3+) 自动跑 `/auto-scaffold:audit --check all --strict`

## 与 quant_core 的关系

```
用户意图
   ↓
plugin (auto-scaffold) 路由
   ↓
skill (audit / plugin-audit / evolve)
   ↓
quant_core.data.adapter (MatrixCatalog.rebuild)
quant_core.data.align (matrix audit)
quant_core.runtime (结果对象 联动, M3+)
   ↓
agent/skills/ + agent/plugins/ + factor/research/ + strategy/research/ + .data/matrix/ + .platform/scaffold_reports/
```

## 状态

- ✅ M2: 3 skill (audit / plugin-audit / evolve), 7 项 audit + 14 维度 plugin-audit, 3 种 evolve action
- ✅ 2026-05-25: 移除 `build` skill (零调用 + 与"手工编写 + sync"工作流脱节), forward 责权下放
- ⬜ M3+: gateway 接入 cron 周期巡检 + standard 孤儿归档语义补全 + experience RAG 联动
