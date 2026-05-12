# SPEC §2.8 matrix-derived 因子声明模板 (条件触发)

> **设计文档**: `.platform/design_docs/matrix_derived_factor_architecture.md` (v2.1, 2026-05-12)
>
> **触发条件**:
> - 研报核心因子的实现依赖另一个"基于 matrix 字段衍生"的中间产物 (如中性化 / 截面 winsorize / 复合算子聚合 / 历史指标聚合)
> - factor.py 中存在 `origin = "matrix_derived"` 的 Factor 类

## 约束

- §2.8 列出的 matrix_derived 因子必须在同一 factor.py 中实际存在 (factor_code 匹配)
- 每个 matrix_derived 因子必须含: factor_code / 类型 / 公式 / 依赖 / frequency / 下游消费方
- 锚点值字段 (★ Q4): **optional** — 原文有则录, 没有则空字段或省略

## 复制到 SPEC.md §2.8 段

```markdown
## §2.8 matrix-derived 因子声明

> 本节列出 research_replication 主因子依赖的所有 matrix_derived 中间因子. 强制回检.

### §2.8.1 因子组清单

| 组名 | 因子数 | 类型 | 上游依赖 | 下游消费方 (research_replication) |
|---|---|---|---|---|
| <group_1> | N | 类型描述 | matrix 名 list | research_replication factor_code list |
| <group_2> | M | 类型描述 | upstream factor_code list | research_replication factor_code list |

### §2.8.2 因子明细

#### §2.8.2.1 <FACTOR_CODE_1> (matrix_derived)

- **factor_code**: <大写, 全局唯一>
- **类型**: matrix_derived
- **公式**: <完整数学公式或文字描述, e.g. `ε = y - X β`, 其中 y=raw factor, X=[industry_dummy, log(mv)]>
- **依赖**:
  - upstream factor: <factor_code list>  # 可选, 多级 matrix_derived 链
  - aux matrix: <matrix 名 list>
- **frequency**: D | W | M | Q | Y
- **下游消费方**: <research_replication factor_code list>
- **锚点值** (optional, 原文有则录):
  - IC mean: <e.g. -0.085>
  - IR: <e.g. 1.42>
  - <其他原文指标>

#### §2.8.2.2 <FACTOR_CODE_2> (matrix_derived)

... (重复同样结构)

### §2.8.3 容忍度声明 (optional)

> 不声明时使用默认: matrix_derived IC ±2%, IR ±0.5 (宽松); research_replication IC ±0.5%, IR ±0.15 (严格).

| factor_code | IC 容忍 | IR 容忍 | 备注 |
|---|---|---|---|
| <FACTOR_CODE> | ±X% | ±Y | 原文给出 IC 锚点严格度 |
```

## 与 align skill 的关系

- align skill 在 §3.1 锚点对账时, 同时对账 §2.8 列出的 matrix_derived 因子 (有锚点时)
- align 容忍度: 按 §2.8.3 声明 (如有) 或默认 (research_replication 严格 / matrix_derived 宽松)

## 与 backtest skill 的关系

- backtest FactorRunner.run_many 自动按 Dependency 拓扑排序, matrix_derived 上游先跑
- 落地路径: `rounds/r[N]/factors/<FACTOR_CODE>/score.parquet` (与 research_replication 同路径, 不分子目录)
- _summary.csv 增加 origin 列, 区分展示

## 例子: hf_tech_factor (复现中信建投高频技术指标)

```markdown
## §2.8 matrix-derived 因子声明

### §2.8.1 因子组清单

| 组名 | 因子数 | 类型 | 上游依赖 | 下游消费方 |
|---|---|---|---|---|
| hf_aggr | 27 | 高频日聚合 (1min → daily) | manual_cn_eq_stock_quote_1m_* | 54 个 hf / hf_decay variant |
| neutralized | 27 | 中性化 (winsorize + 行业+市值 OLS 残差) | 27 raw hf_decay factor + industry + size | (评估端点) |

### §2.8.2 因子明细

#### §2.8.2.1 HF_AGGR_MONEY_FLOW_DAILY (matrix_derived)

- factor_code: HF_AGGR_MONEY_FLOW_DAILY
- 类型: matrix_derived
- 公式: Money_Flow_hf(t) = MA(HLC × VOL, 当日 241 分钟) (SPEC §3.5.2 高频版)
- 依赖:
  - aux matrix: manual_cn_eq_stock_quote_1m_<year>_<{high,low,close,vol}> × 14 年 × 4 字段
- frequency: D
- 下游消费方: HF_TECH_MONEY_FLOW_HF, HF_TECH_MONEY_FLOW_HF_DECAY
- 锚点值: (无, 原文未单独列 hf 中间值)

#### §2.8.2.28 NEUT_MONEY_FLOW_HF_DECAY (matrix_derived)

- factor_code: NEUT_MONEY_FLOW_HF_DECAY
- 类型: matrix_derived
- 公式: ε = y - X β; y = HF_TECH_MONEY_FLOW_HF_DECAY score, X = [industry_dummy, log(negotiablemv)]
- 依赖:
  - upstream factor: HF_TECH_MONEY_FLOW_HF_DECAY
  - aux matrix: gild_cn_eq_stock_industry_zx1_firstindustrycode (as_industry_dummy=True), gild_cn_eq_stock_valuation_1d_negotiablemv
- frequency: M
- 下游消费方: (评估端点)
- 锚点值 (来自 SPEC §4.2.4 hf_decay): IC=-11.51%, IR=2.78, ls_ann=36.55% (但中性化后预期略低)
```
