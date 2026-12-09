---
name: handoff-unpack
description: 研究交付解包验收工具。在接收方 AQH 工作区解包 handoff 交付包 — 落位 (保持原作者命名空间)、契约导入/凭契约重建 matrix、L0-L4 验收门、产出 UNPACK_REPORT.md。触发词：/handoff-unpack、解包研究、接收研究、解压交付包
argument-hint: <aqh_handoff_*.tar.gz> [--prefer local|bundle] [--force] [--skip-smoke]
allowed-tools: [Read, Glob, Grep, Bash]
phase: forward
depends-on:
  - "handoff-pack 产出的交付包"
  - "contract 重建需接收侧 raw 在场 (aqh data pull --raw <dataset>)"
---

# handoff-unpack — 研究交付解包验收

> 在接收方 AQH 工作区解包 [handoff-pack](../handoff-pack/SKILL.md) 产出的交付包: 落位、注册、
> L0-L4 验收, 解完即可 construct / backtest 直接使用。
> 设计决策记录: [DESIGN.md](../DESIGN.md)。三步飞轮: 落位 = forward, L0-L4 验收门 = align。

## 用途

- research 目录落位 — **严格保持发送方原作者命名空间** `<factor|strategy>/<原author>/<name>`
  (多人多方案治理"人隔离", 不迁移到接收者 author 下)
- bundle matrix 落位 (parquet+.md 成对) / contract 依赖 `registry-import --stage draft` +
  凭契约重建; CATALOG 与 StateIndex 自动同步
- ops/&lt;user&gt; 个人算子落位 (`_l2_place_ops`) — manifest `ops_modules` 按发送方原命名空间落回
  `ops/<user>/...`; 本地已有同名不同内容文件 → 落 `<name>.py.incoming` + 告警**不覆盖**,
  内容一致则幂等跳过
- 产出 `UNPACK_REPORT.md` 验收单 (落位后的 research 目录顶层)

> 反模式边界: 包内 parquet 是发送侧 `raw_to_matrix.convert()` 的产物 (".md 成对 + 契约随包"),
> 本 skill 是唯一正规搬运入口 — 在本 skill 之外手工 cp parquet 进 `.data/matrix/` 仍是禁止反模式。

## 入口指令

```bash
.venv/bin/python3 agent/skills/handoff/handoff-unpack/scripts/unpack.py tmp/handoff_out/aqh_handoff_xxx.tar.gz
```

## 参数

| 参数 | 默认 | 说明 |
|---|---|---|
| `--prefer local\|bundle` | 无 | matrix 同名不同内容时的决断 (默认报告两侧区间差异并停, 退出码 5) |
| `--force` | 关 | research 同名目录已存在时备份 `.bak_<ts>` 后覆盖 (默认停, 退出码 4) |
| `--skip-smoke` | 关 | 跳过 L3/L4 (不推荐) |

## 验收门 (退出码即门控信号)

| 门 | 内容 | FAIL 退出码 |
|---|---|---|
| L0 包完整性 | tar 安全解包 (`filter='data'`) + 全文件 sha256 | 2 |
| L1 环境兼容 | core_version 漂移 warn; contract 依赖 raw 水位预检 (warn, 提示 `aqh data pull --raw <dataset>`) | — |
| L2 落位 | research / bundle matrix / contract import+重建 / result 域 / ops 模块 / StateIndex+CATALOG | 4 / 5 / 6 |
| L3 dry-load | 每个 matrix 依赖经 `MatrixAdapter.get_matrix` 实际加载 | 7 |
| L4 smoke | factor: construct `run_checkpoints.py` CP0-2; strategy: strategy.py 可加载 | 7 |

## 门控 (LLM 介入点)

- **退出码 4** (research 冲突): `AskUserQuestion` — 保留本地 / `--force` 覆盖 (旧目录自动备份)
- **退出码 5** (matrix 冲突): 输出含两侧日期区间差异, `AskUserQuestion` 后 `--prefer local|bundle` 重跑
- **退出码 6** (重建失败): 多为接收侧 raw 缺失 — 引导 `aqh data pull --raw <dataset>` 后重跑
- contract 导入安全: 本地库已有同 id 契约时 **skip import** (避免把 published 覆盖降级为 draft)
- 重建区间短于发送侧实测 `date_range` 时 warn (R2: raw 水位不足不静默)

## 输出

- research 落位 + `UNPACK_REPORT.md` 验收单 (L0-L4 结果 / 落位清单 / 警告)
- bundle matrix → `.data/matrix/`; contract matrix 凭契约重建
- StateIndex `factor_research|strategy_research` 实体可查 (`python -m quant_core.state_index list`)

## 上下游

- 上游: [handoff-pack](../handoff-pack/SKILL.md) 产出的 `aqh_handoff_*.tar.gz`
- 依赖: domain lib `agent/skills/handoff/handoff/` + `MatrixBuildExecutor` (契约重建) +
  `registry_sync.import_matrix_contracts` + `post_matrix_operation` + construct `run_checkpoints.py`
- 下游: 接收方直接进入 `/auto-factor-replicate:backtest` 等正常研究流程
- 经验沉淀 (backward): 验收陷阱写 `.data/experience/handoff/`
