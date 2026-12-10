# Plugin: auto-data

> **两大核心职责**：
> 1. **具体数据怎么查**：各数据源的字典、字段口径、表关联、单位/枚举陷阱与取数方式（`gild` / `gogoal` / `ricequant` / `fmp` / `crsp` / `ifind` / `wind` / `mysteel` / `mkt` + 5 个 Gangtise SaaS skill）。
> 2. **数据怎么标准化与质检**：`matrix` / `pool` / `feature` 三层标准数据的命名规范、Schema、PIT 契约、构建规则，以及 `align` / `dq` 质量校验。

## 与 `auto-aliyun` 的权责边界（硬约定）

| 维度 | `auto-data` 负责（规则与字典） | `auto-aliyun` 负责（云上执行与落点） |
|---|---|---|
| 数据查询与盘点 | 各数据源**有什么、字段含义、表间关联与口径陷阱**（如 `gild` / `gogoal` 离线字典） | 云上全域现存数据盘点（[[agent/skills/aliyun/aliyun-data-ops/SKILL.md\|aliyun-data-ops]]）与 PolarDB 实际只读查库（[[agent/skills/aliyun/aliyun-db-readonly/SKILL.md\|aliyun-db-readonly]]） |
| 数据标准化构建 | `[[agent/skills/data/matrix/SKILL.md\|matrix]]`、`[[agent/skills/data/pool/SKILL.md\|pool]]`、`[[agent/skills/data/feature/SKILL.md\|feature]]` 的**构建规则、命名铁律、PIT 契约与质检** | 云上**落地位置与执行**（[[agent/skills/aliyun/aliyun-data-build/SKILL.md\|aliyun-data-build]]）：从 PolarDB / `public/data` 直连构建至 `/lakebase/panyue/private/{matrix,pools,features}/`，遵守 PolarFS 写盘纪律 |
| 本地 raw（保留） | 本地 `.data/raw/` 与 `data/pipeline/` 仍承接 `ricequant` / `ifind` / `fmp` 等 API 类数据源 | 云上已废弃 `private/raw/`，不再落云上个人 raw |
| 资产提交与更新 | 不再包含 `factor-standard` | 统一并入 [[agent/skills/aliyun/aliyun-submit/SKILL.md\|aliyun-submit]]，由用户显式调度 |

## Skill 清单（共 19 个）

- **① 数据查询与字典（9 源 + 5 Gangtise）**：`gild`、`gogoal`、`ricequant`、`fmp`、`crsp`、`ifind`、`wind`、`mysteel`、`mkt`；`gangtise-data`、`gangtise-file`、`gangtise-kb`、`gangtise-agent`、`gangtise-private`。
- **② 数据标准化规则与质检（5 个）**：
  - [matrix](../../skills/data/matrix/SKILL.md) — Matrix 构建规则与 `quant_core.matrix` 总入口（互链 `[[aliyun-data-build]]`）
  - [pool](../../skills/data/pool/SKILL.md) — 股票池/域（Pools）构建规则，`ALL` 全 A 命名与 PIT 成分回放（互链 `[[aliyun-data-build]]`）
  - [feature](../../skills/data/feature/SKILL.md) — 特征数据集/张量包（Features）构建规则，统一按全 A 构建不区分 pool（互链 `[[aliyun-data-build]]`）
  - [align](../../skills/data/align/SKILL.md) — 三方对齐审计
  - [dq](../../skills/data/dq/SKILL.md) — 通用数据质量检查

## 同步与校验

```bash
.venv/bin/python3 bin/sync_agent_context.py
.venv/bin/python3 agent/skills/scaffold/plugin-contract-audit/scripts/audit_contract.py --plugin auto-data --strict
```
