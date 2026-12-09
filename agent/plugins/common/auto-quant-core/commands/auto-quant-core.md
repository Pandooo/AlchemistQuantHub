---
name: auto-quant-core
description: quant_core 自迭代总入口. 路由到 improve (forward) / align (align) / archive (backward). 触发词：/auto-quant-core、改 quant_core、新增 scorer、改 BacktestRunner、bump version
argument-hint: "[<subcommand> args...]"
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
---

# /auto-quant-core — auto-quant-core 主入口

## 用途

quant_core 自迭代的统一入口, 路由到 3 个 skill, 编排三步飞轮 (forward → align → backward). quant_core 是横向标准化模块, 任何改动都涉及上层影响 — 本入口确保 improve → align → archive 完整闭环.

## 触发

```
/quant_core <subcommand> [args...]
/auto-quant-core:<skill_name> [args...]    # 直接路由到 skill
```

## skill 路由表

### forward — improve (改动)

| 入口 | 用途 | 落地 |
|---|---|---|
| `/auto-quant-core:improve <sub>` | 改 quant_core 子模块代码 + 单测 + 文档 + 提议 bump | improve 报告 + `_proposed` 字段 |
| `/auto-quant-core:improve <sub> --bump minor --status alpha` | 同上 + 指定 bump 级别 | 同上 |
| `.venv/bin/python3 agent/skills/core/improve/scripts/check_contract.py` | 仅契约自检 (Public Interfaces 影响范围) | 终端输出 |

**`<sub>` ∈** {data, factor, optimizer, runtime, scorer, spec, strategy, version}

> 改 ops markdown (`quant_core/factor/ops/operators/*.md`) **不走本入口**；P8 下算子是公式文档, 需要作为独立 quant_core 文档评审处理.

### align — align (验证)

| 入口 | 用途 | 报告                                                       |
|---|---|----------------------------------------------------------|
| `/auto-quant-core:align --scope all` | 四项全部检查 | `logs/scaffold_reports/core_align__YYYY-MM-DD.{json,md}` |
| `/auto-quant-core:align --scope tests` | 仅 quant_core 单测 | 同上                                                       |
| `/auto-quant-core:align --scope standard` | 仅 standard 契约测试 (.data/factor/code + .data/strategy/code) | 同上                                                       |
| `/auto-quant-core:align --scope cache` | 仅 cache 复算对比 (M2.5+ 实接) | 同上                                                       |
| `/auto-quant-core:align --scope interfaces` | 仅 Public Interfaces 不变性 | 同上                                                       |
| `/auto-quant-core:align --scope all --strict` | 严格模式 (CI / pre-merge gate) | 同上                                                       |

### backward — archive (归档)

| 入口 | 用途 | 落地 |
|---|---|---|
| `/auto-quant-core:archive --bump <X> --topic <t>` | 主入口: bump + distill + emit-record | `quant_core/version/{current,compatibility}.yaml` + `.data/experience/core/` + settings 派生结果 cache |
| `/auto-quant-core:archive bump-version --bump <X>` | 仅 bump version | `quant_core/version/current.yaml` |
| `/auto-quant-core:archive distill --topic <t>` | 仅经验沉淀 | `.data/experience/core/<t>__YYYY-MM-DD.md` |

## 三步飞轮 (P7) — 完整链路

```
[forward]
  1. 用户意图: 改 quant_core → /auto-quant-core:improve <sub>
  2. agent 检查契约影响范围 (check_contract.py, Public Interfaces 反查)
  3. agent + Edit 工具改代码 + 加单测 + 更新模块 README
  4. improve.py 输出报告 + 提议 bump 级别

[align]
  5. /auto-quant-core:align --scope all
     - check_tests.py: pytest quant_core/
     - check_standard.py: .data/factor/code + .data/strategy/code 全 contract
     - check_cache.py: 抽样 N=5 复算对比 (M2.5+)
     - check_interfaces.py: Public Interfaces ast diff
  6. 报告含 archive_allowed flag
  7. FAIL → AskUser: 路由 improve 修复 / 升 major + deprecation

[backward]
  8. /auto-quant-core:archive --bump <X> --topic <slug>
     - bump_version.py: 写 current.yaml + compatibility.yaml
     - distill_experience.py: 写 .data/experience/core/
     - emit-record (本地 JSON, M3+ gateway 接入后真正落 结果对象)
```

## subcommand 别名 (常用)

| 别名 | 等价 |
|---|---|
| `/quant_core verify` | `/auto-quant-core:align --scope all` |
| `/quant_core release --bump <X>` | `/auto-quant-core:archive --bump <X>` |
| `/quant_core contract` | `python check_contract.py` (仅契约自检) |

## 与其他 plugin 协同

- **ops 公式 markdown** — 不走本插件 (P8 边界), 作为独立 quant_core 文档评审处理
- **`/auto-factor-replicate:backtest` 业务嗅探 / `/auto-strategy-replicate:align`** — 暴露 quant_core bug → 路由本插件 improve
- **`/auto-data:dq` / `/auto-data:align`** — 暴露 align 算法缺陷 → 路由本插件 improve
- **`/auto-scaffold:audit --check standard`** — 暴露契约破坏 → 路由本插件 align
- **archive 后**, 上游 .data/factor/code / .data/strategy/code 包在下次标准化时同步 core_version (跨 plugin 隐式协同)

## 与 quant_core 的关系

本插件**操作**的就是 quant_core 自身. agent 不直接拼 quant_core API, skill 内部调:

```
用户意图
   ↓
plugin (auto-quant-core) 路由
   ↓
skill (improve / align / archive)
   ↓
读/写 quant_core/<sub>/*.py
跑 pytest quant_core/ + .data/factor/code/<>/tests/test_contract.py
读/写 quant_core/version/{current,compatibility}.yaml
   ↓
quant_core/ + .data/experience/core/ + logs/scaffold_reports/ + settings 派生结果 cache
```

## 状态

- ✅ M2: 3 skill 完整 + 4 项 align (cache 复算骨架) + bump 规则完整 + 经验沉淀
- ⬜ M2.5+: cache 复算实接 + standard 契约更细化 (M2 暂只 pytest, 后续接 quant_core.factor.execute_factor + numpy.allclose)
- ⬜ M3+: emit-record 接 gateway 异步队列, archive 触发跨 plugin 通知 (factor/strategy 自动 bump core_version)
