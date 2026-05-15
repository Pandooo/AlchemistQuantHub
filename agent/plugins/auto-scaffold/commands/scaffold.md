---
name: scaffold
description: 全局脚手架 + 治理总入口. 路由到 build (forward) / audit + plugin-audit (align) / evolve (backward). 触发词：/scaffold、新建 skill、新建 plugin、全局审计、插件审计、索引重建、孤儿清理
argument-hint: [<subcommand> args...]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
---

# /scaffold — auto-scaffold 主入口

## 用途

全局脚手架 + 治理的统一入口, 路由到 4 个 skill, 编排三步飞轮 (forward → align → backward)。

## 触发

```
/scaffold <subcommand> [args...]
/auto-scaffold:<skill_name> [args...]    # 直接路由到 skill
```

## skill 路由表

### forward — build (新建)

| 入口 | 用途 | 落地 |
|---|---|---|
| `/auto-scaffold:build skill <name> --domain <d> --plugin <p>` | 新建 skill | `agent/skills/<d>/<name>/` + plugin 软链 + marketplace.json 注册 |
| `/auto-scaffold:build plugin <stem>` | 新建 plugin (慎用, 当前 7 plugin 已覆盖) | `agent/plugins/auto-<stem>/` + 顶层 marketplace 注册 |
| `/auto-scaffold:build factor <name> --user <u>` | 新建 factor 研究池条目 | `factor/research/<u>/<name>/SPEC.md + exploration/ + rounds/` |
| `/auto-scaffold:build strategy <name> --user <u> --category <c>` | 新建 strategy 研究池条目 | `strategy/research/<u>/<c>/<name>/SPEC.md + ...` |
| `/auto-scaffold:build core <sub>` | 新建 quant_core 子模块 | `quant_core/<sub>/__init__.py + README.md + tests/` |

### align — audit (审计)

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
[forward]
  1. 用户意图: 新建 X → /auto-scaffold:build <X>
  2. build.py 模板化生成 + 注册 marketplace + 软链
  3. 自动路由 → /auto-scaffold:audit --check skills 校验 (skill 类型)

[align]
  4. /auto-scaffold:audit --check all (基础设施审计: 周期巡检 / pre-merge / build 后)
  5. /auto-scaffold:plugin-audit --plugin <name> (工作流审计: plugin 里程碑 / 用户触发)
  6. 报告落 .platform/scaffold_reports/ (audit) 或 logs/plugin_audit_report/ (plugin-audit)
  7. 有 FAIL 项 → AskUserQuestion: 修复 / 路由 evolve / 加白名单

[backward]
  7. /auto-scaffold:evolve rebuild-index (派生漂移)
  8. /auto-scaffold:evolve archive-orphans (孤儿归档)
  9. /auto-scaffold:evolve distill (经验沉淀, 写 .data/experience/scaffold/)
```

## subcommand 别名 (常用)

| 别名 | 等价 |
|---|---|
| `/scaffold new-skill <name>` | `/auto-scaffold:build skill <name> ...` (需追加 --domain --plugin) |
| `/scaffold audit` | `/auto-scaffold:audit --check all` |
| `/scaffold plugin-audit <plugin>` | `/auto-scaffold:plugin-audit --plugin <plugin>` |
| `/scaffold rebuild` | `/auto-scaffold:evolve rebuild-index --target all` |
| `/scaffold cleanup` | `/auto-scaffold:evolve archive-orphans --target cache` |

## 与其他 plugin 的协同

- 任何 plugin 想新增 skill, 走 `/auto-scaffold:build skill --plugin <auto-X>` (避免散落手抄)
- factor/strategy 的 spec skill 检测到需要新建池条目, 回调 `/auto-scaffold:build factor|strategy`
- pre-merge git hook (M3+) 自动跑 `/auto-scaffold:audit --check all --strict`

## 与 quant_core 的关系

agent 不直接拼 quant_core API, skill 内部调:

```
用户意图
   ↓
plugin (auto-scaffold) 路由
   ↓
skill (build / audit / plugin-audit / evolve)
   ↓
quant_core.data.adapter (MatrixCatalog.rebuild)
quant_core.data.align (matrix audit)
quant_core.runtime (结果对象 联动, M3+)
   ↓
agent/skills/ + agent/plugins/ + factor/research/ + strategy/research/ + .data/matrix/ + .platform/scaffold_reports/
```

## 状态

- ✅ M2: 4 skill 完整 (build/audit/plugin-audit/evolve), 7 项 audit + 14 维度 plugin-audit, 5 种 build target, 3 种 evolve action
- ⬜ M3+: gateway 接入 cron 周期巡检 + standard 孤儿归档语义补全 + experience RAG 联动