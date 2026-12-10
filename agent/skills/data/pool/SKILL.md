---
name: pool
description: 股票池 / 研究域（Pools）标准化构建规则定义（命名规范、ALL 全 A 口径、PIT 成分回放、过滤规则与元数据契约）。本 skill 负责「怎么构建池」的业务与结构规范；云上落盘路径与执行见 auto-aliyun 的 aliyun-data-build。触发词：/auto-data:pool、股票池构建、建 pool、全 A 池、成分股池。插件：auto-data
allowed-tools: [Read, Glob, Grep, Bash, AskUserQuestion]
---

# /auto-data:pool — 股票池 / 域（Pools）标准化构建规则

> **权责边界（双向 wiki-link）**：
> - **本 skill（`auto-data`）**负责：股票池/域的**命名规则、字段/索引契约、PIT 成分回放口径、过滤条件透明度与质量检查标准**。
> - **云上落盘位置与写盘执行** → [[agent/skills/aliyun/aliyun-data-build/SKILL.md|aliyun-data-build]]（落 `/lakebase/panyue/private/pools/`）。
> - 相关标准化规则：[[agent/skills/data/matrix/SKILL.md|matrix]] · [[agent/skills/data/feature/SKILL.md|feature]] · [[agent/skills/data/dq/SKILL.md|dq]]。

---

## 一、核心命名与粒度铁律

1. **命名规范**：按市场/成分/过滤口径语义命名，**严禁包含项目名或轮次号**（禁止出现 `factorgcl` / `r5` / `r6` 等）。
2. **全 A 池统一标签**：全市场 A 股股票池一律使用 `ALL` 标签命名（如 `ALL.parquet`）；常见指数/子域池使用标准稳定代码（如 `HS300`、`ZZ500`、`ZZ1000`、`ZZ2000`、`ALL_EX_ST_NEW365`）。
3. **特征与池解耦**：特征集（[[agent/skills/data/feature/SKILL.md|feature]]）统一按全 A 构建不区分 pool；池文件作为独立布尔/权重掩码，在训练、评估、回测消费时按需叠加。

## 二、数据结构与 PIT 契约

- **标准宽表形态**：`index = trading_date`（`datetime64[ns]` 交易日），`columns = symbol`（统一 `code_style` 证券代码，如 `000001.XSHE`），`values = bool`（或成分权重 `float32/float64` + 布尔在池定义）。
- **严格 PIT（杜绝前视偏差）**：
  - 指数成分必须按成分生效日/变动表回放，严禁拿最新一期成分反推历史；
  - ST/*ST、停牌、退市、次新（如上市满 N 个交易日/自然日）、北交所/科创板/创业板过滤均须使用 T 日已知状态（`ann_date <= T`）。
- **必须配套同名 `.md` 说明文档**，写清：数据源与上游表、证券代码风格、过滤规则逐条定义、时间覆盖与停牌/退市边界、构建脚本路径。

## 三、质量检查清单（落盘前必过）

1. 交易日历连续性：与基准交易日历逐日核对，无缺失交易日、无非交易日脏行。
2. 截面覆盖度趋势：每日有效成分数变化平滑合理（如 HS300 ≈ 300、ZZ500 ≈ 500、全 A 随年份单调上升无断崖）。
3. 可复现脚本留痕：保留确定性构建脚本，以便后续按需经 [[agent/skills/aliyun/aliyun-submit/SKILL.md|aliyun-submit]] 与成品一起发布。
