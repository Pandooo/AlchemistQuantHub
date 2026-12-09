---
name: auto-scaffold
description: 全局治理总入口. 路由到 plugin-build / audit / plugin-contract-audit / workflow-audit / evolve. 触发词：/auto-scaffold、全局审计、插件审计、插件构建、索引重建、孤儿清理
argument-hint: [<subcommand> args...]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
---

# /auto-scaffold — auto-scaffold 主入口

## 用途

全局治理的统一入口, 路由到 5 个 skill (plugin-build / audit / plugin-contract-audit / workflow-audit / evolve), 编排 plugin 构建、契约审计、工作流语义审计与治理后处置。

新建普通对象仍由开发者**手工编写 + `bin/sync_agent_context.py`** 完成；新建 common/private plugin 时走 `plugin-build` 获取标准骨架和契约模板。

## 触发

```
/scaffold <subcommand> [args...]
/auto-scaffold:<skill_name> [args...]    # 直接路由到 skill
```

## skill 路由表

### forward — plugin-build

新建 common/private plugin 走标准工程流程:

| 类型 | 落地步骤 |
|---|---|
| common plugin | `/auto-scaffold:plugin-build --name auto-<stem> --tier common` 生成/指导 README、marketplace、commands、SKILL.md 模板 |
| private plugin | `/auto-scaffold:plugin-build --name auto-<stem> --tier private --domain factor|strategy|model` 生成/指导 private 契约, 必须含 `standard` skill |
| skill | 手工建 `agent/skills/<domain>/<name>/SKILL.md + scripts/ + templates/`; 把 `<name>` 加到挂载 plugin 的 `marketplace.json#skills`; 跑 sync 重建派生面 |
| factor 池条目 | 手工建 `factor/<user>/<name>/SPEC.md + exploration/ + rounds/` (FactorClassRegistry 扫盘发现, 无需注册) |
| strategy 池条目 | 手工建 `strategy/<user>/<cat>/<name>/SPEC.md + exploration/ + rounds/` |
| quant_core 子模块 | 手工建 `quant_core/<sub>/__init__.py + README.md + tests/` |

建完后**必须**路由到 `/auto-scaffold:audit` 校验完整性.

### align — audit (基础设施审计)

| 入口 | 用途 | 报告                                                  |
|---|---|-----------------------------------------------------|
| `/auto-scaffold:audit --check all` | 七项全部检查 | `logs/scaffold_reports/audit__YYYY-MM-DD.{json,md}` |
| `/auto-scaffold:audit --check p11` | 仅 P11 独立性 | 同上                                                  |
| `/auto-scaffold:audit --check skills` | SKILL.md 全覆盖 + frontmatter | 同上                                                  |
| `/auto-scaffold:audit --check marketplace` | marketplace.json schema | 同上                                                  |
| `/auto-scaffold:audit --check pool` | factor/strategy 池索引 ↔ 目录 | 同上                                                  |
| `/auto-scaffold:audit --check matrix` | matrix CATALOG ↔ 文件 + .md 4 节 | 同上                                                  |
| `/auto-scaffold:audit --check standard` | standard 包完整性 + sha256 | 同上                                                  |
| `/auto-scaffold:audit --check cache` | cache 孤儿 | 同上                                                  |
| `/auto-scaffold:audit --check all --strict` | 严格模式 (FAIL 退出 1, CI 用) | 同上                                                  |

### align — plugin-contract-audit (插件契约审计)

| 入口 | 用途 | 报告                                                           |
|---|---|--------------------------------------------------------------|
| `/auto-scaffold:plugin-contract-audit --plugin <name>` | 校验 tier、输入输出契约、standard skill、research catalog、quant_core 单向依赖 | `logs/scaffold_reports/plugin_contract__<name>__<date>.json` |
| `/auto-scaffold:plugin-contract-audit --plugin <name> --strict` | 严格模式, FAIL 退出 1 | 同上                                                           |

### align — workflow-audit (插件工作流语义审计)

| 入口 | 用途 | 报告 |
|---|---|---|
| `/auto-scaffold:workflow-audit --plugin <name>` | 14 维度工作流语义审计 (quant_core 耦合 / 脚本扩展 / 语义冲突 / 飞轮覆盖 / 经验闭环 / 门控协议 / 产物链 / 跨 plugin 边界 / 成熟度等) | `logs/plugin_audit_report/<plugin>_workflow_audit_<date>.html` |
| `/auto-scaffold:workflow-audit --plugin <name> --baseline auto-factor-replicate` | 指定基线对比 | 同上 |
| `/auto-scaffold:workflow-audit --plugin <name> --open-dims D1,D3,D9` | 仅展开指定维度 | 同上 |

### backward — evolve (处置)

| 入口 | 用途 | 落地 |
|---|---|---|
| `/auto-scaffold:evolve rebuild-index --target all` | 重建所有派生索引 | StateIndex scan_all + matrix `CATALOG.md` |
| `/auto-scaffold:evolve archive-orphans --target cache` | 孤儿归档 | `.data/archive/orphans/` |
| `/auto-scaffold:evolve distill --topic <t>` | 经验沉淀 | `.data/experience/auto-scaffold/{user}/entries/<t>__YYYY-MM-DD.md` |

## 三步飞轮 (P7) — 完整链路

```
[forward]  (开发者负责, 不在本插件)
  1. 手工建 agent/skills/<domain>/<name>/；或调 plugin-build 生成 agent/plugins/<common|private>/auto-<stem>/
  2. 更新挂载 plugin 的 marketplace.json#skills
  3. 跑 .venv/bin/python3 bin/sync_agent_context.py 重建派生面
  4. 路由 → /auto-scaffold:audit --check skills 校验

[align]
  5. /auto-scaffold:audit --check all (基础设施审计: 周期巡检 / pre-merge / 新建后)
  6. /auto-scaffold:plugin-contract-audit --plugin <name> (契约审计: common/private 边界)
  7. /auto-scaffold:workflow-audit --plugin <name> (工作流语义审计: plugin 里程碑 / 用户触发)
  8. 报告落 logs/scaffold_reports/ (audit/contract) 或 logs/plugin_audit_report/ (workflow)
  8. 有 FAIL 项 → AskUserQuestion: 修复 / 路由 evolve / 加白名单

[backward]
  9.  /auto-scaffold:evolve rebuild-index (派生漂移)
  10. /auto-scaffold:evolve archive-orphans (孤儿归档)
  11. /auto-scaffold:evolve distill (经验沉淀, 写 .data/experience/auto-scaffold/{user}/entries/)
```

## subcommand 别名 (常用)

| 别名 | 等价 |
|---|---|
| `/scaffold audit` | `/auto-scaffold:audit --check all` |
| `/scaffold plugin-build <plugin>` | `/auto-scaffold:plugin-build --name <plugin>` |
| `/scaffold contract-audit <plugin>` | `/auto-scaffold:plugin-contract-audit --plugin <plugin>` |
| `/scaffold workflow-audit <plugin>` | `/auto-scaffold:workflow-audit --plugin <plugin>` |
| `/scaffold rebuild` | `/auto-scaffold:evolve rebuild-index --target all` |
| `/scaffold cleanup` | `/auto-scaffold:evolve archive-orphans --target cache` |

## 与其他 plugin 的协同

- **跨模块完整性巡检** → 调 `/auto-scaffold:audit`, 周期 cron 触发 (M3+ gateway)
- **某 plugin 重大改动后** → 先调 `/auto-scaffold:plugin-contract-audit --plugin <name>` 做契约审计, 再调 `/auto-scaffold:workflow-audit --plugin <name>` 做 14 维度深审
- **派生索引漂移修复** → 调 `/auto-scaffold:evolve rebuild-index`
- **pre-merge git hook** (M3+) 自动跑 `/auto-scaffold:audit --check all --strict`

## 与 quant_core 的关系

```
用户意图
   ↓
plugin (auto-scaffold) 路由
   ↓
skill (plugin-build / audit / plugin-contract-audit / workflow-audit / evolve)
   ↓
quant_core.data.adapter (MatrixCatalog.rebuild)
quant_core.data.align (matrix audit)
quant_core.runtime (结果对象 联动, M3+)
   ↓
agent/skills/ + agent/plugins/ + factor/ + strategy/ + .data/matrix/ + logs/scaffold_reports/
```

## 状态

- ✅ M2: 5 skill (plugin-build / audit / plugin-contract-audit / workflow-audit / evolve), 7 项 audit + 契约审计 + 14 维度 workflow-audit, 3 种 evolve action
- ✅ 2026-05-25: 移除 `build` skill (零调用 + 与"手工编写 + sync"工作流脱节), forward 责权下放
- ⬜ M3+: gateway 接入 cron 周期巡检 + standard 孤儿归档语义补全 + experience RAG 联动
