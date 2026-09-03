# SPEC — composite_csp

> **用途**：人与助理在动代码之前对齐逻辑的"合约文件"。
>
> **★ BaseFactor 注册字段 (必填, 与 factor.py Factor 类一一对应)**:
> - **factor_code**: `COMPOSITE_CSP`
> - **factor_name**: `复合K线形态选股因子`
> - **author**: `panyue`
> - **version**: `0.2.1`
> - **category**: `other`
> - **market**: `CN_STOCK`
> - **frequency**: `M`
> - **description**: `基于多周期K线组合形态历史IR的复合CSP选股因子，多维度超额收益标签综合`
>
> **★ SPEC 独有字段 (BaseFactor 无)**:
> - **来源类型**: `research_replication`
> - **来源报告**: `K线形态信息中的alpha（国盛证券）`
> - **文献ID**: manual_20260328_7757c9
> - **因子族**: `kline_csp` (关联 standard/value/kline_csp_proxy/ — 该因子为简化代理版, 本因子为忠实复现版)
> - **风格预分类**: `技术面 / K线形态 / 短期反转`
> - **架构路径**: `single_stage`
> - **架构依据**: `全部计算 (形态分类→IR查表→多周期聚合→多标签合成→中性化) 在单次 calc() 内完成。中间产物 (形态编码、IR映射表) 为临时变量, 不具备独立因子评估价值, 无需 matrix_derived。`

---

## 1 来源

- **报告标题**: 量化专题报告：K线形态信息中的alpha
- **中文名**: K线形态alpha
- **文献ID**: manual_20260328_7757c9
- **作者/机构**: 缪铃凯 刘富兵 / 国盛证券
- **地址**: `.data/literature/docs/manual/20240907-国盛证券-国盛证券量化专题报告：K线形态信息中的alpha.pdf`
- **复现起止时间**: 2026-05-26 ~
- **依赖报告**:

  | doc_id | 标题 | 依赖内容 | 影响章节 | 已读状态 |
  |---|---|---|---|---|
  | — | 无 | 方法论自包含, 无跨报告依赖 | — | — |

- **关键章节摘录**:
  - p3 (§一): K线基础变量 3 个公式 (body / upper_shadow / lower_shadow), 以 preclose 归一化
  - p4 (§一): 经典形态定义阈值; 放量/缩量定义 (±20% × MA20); 顶底部区域定义
  - p6 (§二): 单根K线 24 种分类 (涨跌 2 × 实体 3 × 影线 4); 日线聚合周线公式
  - p7 (§二): 组合形态 3 × 24³ = 41,472 种; 成交量比例 > 1.2 放量 / < 0.8 缩量; 多周期 1~10 日线
  - p7 (§二): 滚动验证: 每年 4 年数据 (3 年训练 + 1 年验证), top100 看多/看空, 区间 2014.1.1~2024.7.1
  - p11 (§4.1): CSP 因子构建核心公式 `csp_{s,T} = Σ(t=T-19..T) ir_{pattern}` + 行业市值中性化
  - p11 (图表22): CSP 分年绩效: IC 4.5% / ICIR 2.97 / 多空 17.0%
  - p13 (§4.2): 复合 CSP: 多周期 + 多维度标签合成
  - p14 (图表29): 复合 CSP: IC 9.6% / ICIR 4.13 / 多空 32.3%
  - p14 (图表30): 复合 CSP 分域 + 分窗口绩效表
- **暂停推进**: 否
- **暂停原因**: —
- **是否废弃**: 否
- **废弃原因**: —
- **本轮研究决议 (2026-06-01)**: 用户确认撤回已入库 standard v1, r3 重新 full align。新一轮研究中市场行情、行业信息、估值数据主动切换到 ricequant; 由此造成的数据口径漂移不作为阻塞项, 但需要在 align 中单独记录。
- **r3 align 修订 (2026-06-01)**: 用户指出多头累计与原文差距过大后, r3 不再判定为可入 standard。后续 r4 必须拆分“形态输入价格口径”和“收益评价价格口径”: K线形态输入仍按原文使用原始 OHLC / prev_close, 但 forward return、IC、NAV、分组收益需优先按复权收益评价并与原文图表23/24、图表29重新对账。

---

## 2 经济逻辑

**市场低效来源**: K线形态编码了市场参与者的群体心理和交易行为模式。连续多根K线的组合形态 (方向 + 实体 + 影线 + 成交量) 蕴含了供需力量对比、趋势延续/反转的概率信息。某些特定形态组合在历史数据中持续表现出对未来收益的预测能力, 本质上是市场行为惯性 (behavioral inertia) 的定量化捕捉。📖 p5

**为何持续**:
- 技术分析的群体信仰 (self-reinforcing): 足够多的交易者基于形态信号交易, 使形态信号具有自我实现效应
- 信息处理能力差异: 量化方法可从数万种形态中系统筛选有效模式, 而人类交易者只能关注少数经典形态
- 低频滚动更新: 每月重新估算形态 IR, 适应市场环境变化 📖 p7-8

**何时失效**:
- 市场微观结构剧变 (如 T+0 改革), 改变日内价格形成机制
- 算法交易比例过高, 消除形态信号的行为学基础
- 报告自述: "技术分析理论基于历史规律总结, 市场环境变化可能导致失效" 📖 p18

---

## 3 参数词汇表

### 基础参数

| 参数名 | 含义 | 单位 | 当前值 | 约束 | 溯源 |
|--------|------|------|--------|------|------|
| body_thresholds | 实体宽度分类阈值 | 比例 | (0.015, 0.03) | 小 < 1.5%; 中 1.5%~3%; 大 ≥ 3% | 📖 p6 |
| shadow_threshold | 影线长短分界线 | 比例 | 0.02 | 长 ≥ 2%; 短 < 2% | 📖 p6 |
| volume_high_ratio | 放量判定阈值 | 比率 | 1.2 | 成交额 / MA20 均值 > 1.2 为放量 | 📖 p7 |
| volume_low_ratio | 缩量判定阈值 | 比率 | 0.8 | 成交额 / MA20 均值 < 0.8 为缩量 | 📖 p7 |
| volume_ma_window | 成交额均值窗口 | 交易日 | 20 | 过去 20 日成交额均值 | 📖 p4 |
| n_combine_bars | 组合K线根数 | 根 | 3 | 连续 3 根聚合K线构成组合形态 | 📖 p7 |
| agg_periods | 多周期聚合天数 | 交易日 | (1,2,3,4,5,6,7,8,9,10) | 从 1 日线到 10 日线 | 📖 p7, p13 |
| training_years | 形态 IR 估计训练窗口 | 年 | 3 | 前 3 年为统计区间 | 📖 p7 |
| forward_return_window | 形态对应未来收益窗口 | 交易日 | 20 | 对应未来 20 日超额收益 | 📖 p7, p8, p11 |
| csp_lookback | CSP 因子加总回看窗口 | 交易日 | 20 | csp = Σ(t=T-19..T) ir | 📖 p11 |
| labels | 多维度超额收益标签 | — | (market_excess, industry_excess, style_residual) | 3 种标签取均值; 标签收益使用复权 close 计算 | 📖 p13 [假设: 原文举例 "全市场超额 / 行业超额 / 风格残差", 未完整列举; 取此 3 种] |
| n_groups | 分组数 | — | 10 | 截面 10 分组 | 📖 p11 |

### 周期参数

| 周期类型 | 值 | 溯源 |
|---------|-----|------|
| 因子值刷新周期 (frequency) | M (月度) | 📖 p11 "每个月根据过去 3 年样本" |
| 调仓周期 (rebal_period) | M (月度) | 📖 p11 图表22 分年为月度 |

---

## 4 因子定义

### 4.1 K线基础表征变量 (3 个) 📖 p3

对任意单根K线 (日线或聚合K线):

```
body         = abs(open - close) / preclose
upper_shadow = (high - max(open, close)) / preclose
lower_shadow = (min(open, close) - low) / preclose
```

其中 `preclose` 为交易所除权后前收盘价。

### 4.2 单根K线分类 (24 种) 📖 p6

**维度 1: 涨跌方向** (2 类):
- 阳线 (`direction=0`): `close >= open` [假设: 原文 "涨跌幅大于 0", 等于 0 时归阳线, 用 `>=`]
- 阴线 (`direction=1`): `close < open`

**维度 2: 实体宽度** (3 类):
- 小 (`body_size=0`): `body < 0.015`
- 中 (`body_size=1`): `0.015 <= body < 0.03`
- 大 (`body_size=2`): `body >= 0.03`

**维度 3: 影线类型** (4 类):
- 长上影 (`shadow_type=0`): `upper_shadow >= 0.02 AND lower_shadow < 0.02`
- 长上下影 (`shadow_type=1`): `upper_shadow >= 0.02 AND lower_shadow >= 0.02`
- 长下影 (`shadow_type=2`): `upper_shadow < 0.02 AND lower_shadow >= 0.02`
- 短上下影 (`shadow_type=3`): `upper_shadow < 0.02 AND lower_shadow < 0.02`

**编码**: `kline_type = direction * 12 + body_size * 4 + shadow_type`
→ 范围 [0, 23], 共 24 种

### 4.3 日线聚合 📖 p6

对连续 `i` 根日线 (t=1,2,...,i) 聚合为单根K线:

```
agg_open     = open[t=1]           (第 1 根的开盘价)
agg_close    = close[t=i]          (最后一根的收盘价)
agg_high     = max(high[1..i])
agg_low      = min(low[1..i])
agg_amount   = sum(amount[1..i])
agg_preclose = preclose[t=1]       [假设: 原文仅描述 OHLCV 聚合, preclose 取第 1 根的前收盘价,
                                    使 body/shadow 相对于聚合期初基准]
```

### 4.4 成交量标签 (3 类) 📖 p7

```
volume_ratio = agg_amount / (MA20_daily_amount * period)
```

其中 `MA20_daily_amount` = 过去 20 个交易日的日均成交额。

- 放量 (`vol_label=2`): `volume_ratio > 1.2`
- 常量 (`vol_label=1`): `0.8 <= volume_ratio <= 1.2`
- 缩量 (`vol_label=0`): `volume_ratio < 0.8`

### 4.5 组合形态编码

连续 3 根聚合K线: K₁ (最早) → K₂ (中间) → K₃ (最新, 即当日) + 成交量标签:

```
pattern_id = vol_label * 24³ + type_K1 * 24² + type_K2 * 24 + type_K3
```

- `type_K1/K2/K3` 为 3 根聚合K线各自的 24 种类型编码 (§4.2)
- `vol_label` 取 K₃ (最新一根) 的成交量标签 (§4.4)

→ 总数: 3 × 24³ = **41,472 种**

**口径歧义消融**:
- volume_label 取哪根K线: [假设] 取最新一根 K₃ 的 volume_ratio。原文 p7 "结合价格形态和成交量变化信息" 未明确, 图表 11 示意图成交量标注在最新时点。
- 缺失值处理: [假设] 当 3 根K线中任一为 NaN (上市天数不足等), `pattern_id = NaN`, 不参与 IR 计算和 CSP 求和。

### 4.6 形态 IR 计算 (月度滚动) 📖 p7, p11

每月月末 (日期 T), 使用训练窗口 `[T - 756 - 20, T - 20]` (约 3 年) 的数据:

1. 对全 A 市场所有 (stock s, date t) 样本, 其中 `t ∈ [T-756-20, T-20]`:
   - 标记形态 `pattern_{s,t}` (由 §4.5 编码)
   - 计算对应标签下的未来 20 日收益 `ret_{s,t}` (定义见下)
2. 对每种形态 p, 汇总: `ret_p = {ret_{s,t} | pattern_{s,t} = p}`
3. 计算信息比率: `ir_p = mean(ret_p) / std(ret_p)` 📖 p11
   - 若 `std(ret_p) = 0` 或样本不足 (< 10 个), 则 `ir_p = 0` [假设]

**3 种标签下 ret 的定义** 📖 p13:

| 标签 | ret 定义 | 说明 |
|------|---------|------|
| market_excess | `R_{s,t→t+20} - mean_cross(R_{·,t→t+20})` | 个股 20 日收益 − 全市场截面等权平均 20 日收益 |
| industry_excess | `R_{s,t→t+20} - mean(R_{j,t→t+20}, j ∈ same_industry_s)` | 个股 20 日收益 − 同行业等权平均 20 日收益 |
| style_residual | `residual(R_{s,t→t+20} ~ industry_dummy + log_mktcap)` | 截面回归残差: 20 日收益对行业哑变量 + 对数流通市值回归后的残差 |

其中 `R_{s,t→t+20} = adj_close_{s,t+20} / adj_close_{s,t} - 1`。K线形态分类仍使用原始 OHLC / prev_close; 形态历史表现标签与回测收益评价使用复权收益, 避免分红送转污染多头累计。

**时间对齐 (防前视)**:
- 训练窗口最后日期为 `T - 20`: 因为 t 时刻的样本需要 t+20 的收盘价来计算收益, 所以最晚可用样本日期为 `T - 20` (其 20 日后收益到 T, 在 T 时刻已可观察)
- 训练窗口最早日期: `T - 756 - 20` (向前 3 年)

### 4.7 CSP 因子值计算 📖 p11

对于给定聚合周期 `i` 和标签 `l`:

```
csp_{s,T,i,l} = Σ(t = T-19 to T) ir_{pattern_{s,t,i}, l}
```

即: 过去 20 个交易日, 每天查找当日形态 pattern 对应的 ir 值, 加总。

### 4.8 复合 CSP 合成 📖 p13

```python
# Step 1: 每个 label, 对所有 period 求和
for l in labels:
    csp_label[l] = sum(csp_{s,T,i,l} for i in agg_periods)

# Step 2: 跨 label 取均值
composite_csp = mean(csp_label[l] for l in labels)
```

### 4.9 截面中性化 📖 p11

最终因子值: 截面上对 **行业哑变量 + log(流通市值)** 做 OLS 回归, 取残差。原文为中信一级行业; r3 按用户确认切换为 ricequant 行业变更历史 code。

```python
design = [industry_dummies, log(a_share_market_val)]
factor_value = OLS(composite_csp ~ design).residuals
```

**环节裁决**: 原文 p11 将行业/市值中性化写在 CSP 因子构建里, 所以它属于 `calc()` 内的最终因子值计算, 不是 `FactorScoreBacktestParams.neutralize_industry`。本 SPEC 保持 `SPEC.7 neutralize_industry=false`; `standardize=rank_pct` 仅用于 backtest 分组排序, 不把 CSP 残差再做报告未要求的 z-score 标准化。

**代码方向声明**: 因子值越大 → 越看多 (CSP > 0 = 过去 20 日形态以历史看多形态为主)。`pd.qcut` 时 Group 0 = 因子最小 (空头), Group N-1 = 因子最大 (多头)。不需要取负号。

---

## 5 数据合约

### 输入 matrix

| 用途 | matrix 名 | 字段含义 | 频率 | 状态 |
|------|-----------|---------|------|------|
| 开盘价 | `ricequant_cn_eq_stock_quote_1d_open` | 日开盘价 (不复权) | D | ✅ |
| 最高价 | `ricequant_cn_eq_stock_quote_1d_high` | 日最高价 (不复权) | D | ✅ |
| 最低价 | `ricequant_cn_eq_stock_quote_1d_low` | 日最低价 (不复权) | D | ✅ |
| 收盘价 | `ricequant_cn_eq_stock_quote_1d_close` | 日收盘价 (不复权) | D | ✅ |
| 前收盘价 | `ricequant_cn_eq_stock_quote_1d_prev_close` | 交易所除权后前收盘价 | D | ✅ |
| 成交额 | `ricequant_cn_eq_stock_quote_1d_total_turnover` | 日成交金额 | D | ✅ |
| 复权因子 | `ricequant_cn_eq_stock_quote_1d_adj_factor` | ex_cum_factor, 用于标签收益与回测收益评价 | D/event ffill | ✅ |
| 行业分类 | `ricequant_cn_eq_stock_industry_change_industry_code` | ricequant 行业变更历史映射 code | event_state_snapshot | ✅ |
| 流通市值 | `ricequant_cn_eq_stock_valuation_1d_a_share_market_val` | A 股流通市值 | D | ✅ |

### Dependency 窗口设计

| matrix 组 | window | 计算依据 |
|-----------|--------|---------|
| OHLCV + prev_close + amount + adj_factor | 850 | 训练 756d + 前瞻排除 20d + 聚合偏移 30d + buffer 44d |
| industry | 850 | style_residual / industry_excess 标签逐训练日使用 t 日 PIT 行业; 最终中性化取 T 日最新行业 |
| market_cap | 850 | style_residual 标签逐训练日使用 t 日市值; 最终中性化取 T 日最新市值 |

### 数据缺口表

| 缺失 matrix | 来源 raw | raw 字段 | 构建动作 | 阻塞环节 |
|-------------|---------|---------|---------|---------|
| — | — | — | — | — |

> r3 已按用户确认切换到 ricequant 口径。OHLCV / prev_close / total_turnover 均已有 matrix; 行业变更历史通过 `data/pipeline/sources/ricequant/cn_cs_industry_change/build_industry_matrix.py` 构建为 event-state snapshot matrix。

### 数据源切换对照 (原文 Wind → r3 实际 ricequant)

| 原文源 | 实际源 | 字段 | 语义差异 | 影响评估 |
|--------|--------|------|---------|---------|
| Wind | 米筐 (ricequant) | OHLCV + prev_close | 数据商口径差异; 均为不复权日行情, 仅用于形态分类 | 用户确认主动切换, align 记录但不阻塞 |
| Wind | 米筐 (ricequant) | adj_factor | 标签收益与回测收益评价使用复权收益 | r3 多头累计审计后新增 |
| Wind | 米筐 (ricequant) | total_turnover (成交额) | 米筐字段为日成交额, 单位以 matrix 元数据为准 | 用户确认主动切换, 阈值边界样本可能变化 |
| Wind | 米筐 (ricequant) | 行业分类 | raw 未声明申万/中信标准, 行业名称与申万一级基本吻合; 已映射为稳定数值 code | 不再追求 gild 中信一级一致; 作为 r3 研究口径 |
| Wind | 米筐 (ricequant) | 流通市值 | `a_share_market_val` = A 股流通市值 | 少量数据源时点差异 |

### 字段语义交叉验证记录

| matrix | SPEC 预期 | .md 实际描述 | 判定 |
|--------|----------|------------|------|
| `ricequant_cn_eq_stock_quote_1d_open` | 日开盘价, 不复权 | "OTV dual index ann==biz, 不复权, 2000~2026" | ✅ |
| `ricequant_cn_eq_stock_quote_1d_close` | 日收盘价, 不复权 | "OTV dual index ann==biz, 不复权, 2000~2026" | ✅ |
| `ricequant_cn_eq_stock_quote_1d_adj_factor` | 复权因子 | "daily ffilled ex_cum_factor, 2000~2026" | ✅ |
| `ricequant_cn_eq_stock_quote_1d_high` | 日最高价, 不复权 | 同源, 同结构 | ✅ |
| `ricequant_cn_eq_stock_quote_1d_low` | 日最低价, 不复权 | 同源, 同结构 | ✅ |
| `ricequant_cn_eq_stock_industry_change_industry_code` | PIT 行业分类 code | "event_state_snapshot; RiceQuant interval raw -> complete event-date state" | ✅ |
| `ricequant_cn_eq_stock_valuation_1d_a_share_market_val` | A 股流通市值 | "a_share_market_val, 2005~present, daily" | ✅ |

---

### 5.5 Mask 声明

不设 mask。原文 §4 因子构建未提及 ST / 停牌 / 涨跌停过滤条件 📖 p11。停牌股 (成交额 = 0) 导致 `MA20 = 0 → volume_ratio = inf → NaN`, 自然从形态统计中排除。

---

## 6 因子集声明

> r4 起包含 1 个主复现因子 + 1 个原文图表级诊断因子。`BASIC_CSP_WEEKLY` 只用于复刻原文图表23/24与校准多头累计口径, 不作为 standard 入库目标。

| 类名 | factor_code | factor_name | category | frequency | origin | 上游依赖 | 下游消费方 | 备注 |
|---|---|---|---|---|---|---|---|---|
| `Factor` | `COMPOSITE_CSP` | 复合K线形态选股因子 | other | M | research_replication | — | — | 主因子 |
| `BasicCSPWeekly` | `BASIC_CSP_WEEKLY` | 基础周线CSP诊断因子 | other | M | research_replication | — | — | 原文4.1诊断用途: 连续3根周线形态 + 全市场超额标签, 用于图表23/24复刻; 不作为 standard 入库目标 |

---

## 7 Backtest参数表

### 7.1 score 计算参数 (FactorRunner.run_many)

| 参数 | 当前值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `start` | `2014-01-01` | 必填 | 📖 p7, p11 | score 计算起点 | 与原文回测起始一致 |
| `end` | `2024-07-01` | 必填 | 📖 p7, p11 | score 计算终点 | 与原文回测截止一致 |
| `universe` | `all_market` | 必填 | 📖 p11 | 全 A 股票池 | 与 `ids` 二选一 |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 非默认 | SPEC.5 | runner 日期/价格对齐 | 原文 Wind 行情切换为 ricequant close |
| `adj_factor_field` | `None` | 非默认 | [引擎参数说明] | FactorRunner 的日期/价格对齐不额外复权 | factor.py 已显式依赖 `ricequant_cn_eq_stock_quote_1d_adj_factor` 计算标签收益; K线形态输入仍用不复权 OHLC |

### 7.2 标准 Backtest 参数 (FactorScoreBacktestParams)

| 参数 | 当前值 | 默认值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---:|---|---|---|---|
| `rebalance_period` | `20` | 无 | 必填 | 📖 p11, p14 | 收益评价窗口/持有期 | 原文预测窗口 20 日收益 |
| `entry_lag` | `1` | `1` | 建议显式 | [假设] | T 日信号次日建仓 | 原文未写建仓延迟 |
| `n_groups` | `10` | `10` | 建议显式 | 📖 p11 | 十分组测试 | 原文称 10 分组区分度良好 |
| `direction` | `high` | `high` | 建议显式 | SPEC.4 | 高分做多 | CSP > 0 = 历史看多形态占优 |
| `universe` | `all_market` | `None` | 非默认时必填 | 📖 p11 | 回测股票池 | 全 A |
| `start` | `2014-01-01` | `None` | 非默认时必填 | 📖 p7, p11 | Backtest 起点 | 与 score 起点一致 |
| `end` | `2024-07-01` | `None` | 非默认时必填 | 📖 p7, p11 | Backtest 终点 | 与 score 终点一致 |
| `fuzzy_rebalance_start` | `false` | `true` | 非默认时必填 | [假设] | 固定月末调仓起点 | 原文为月度调仓, 不做多起点平均 |
| `winsorize_sigma` | `3.0` | `3.0` | 建议显式 | [默认] | 截面极值处理 | 因子 calc 已做行业/市值残差, backtest 保持默认 |
| `standardize` | `rank_pct` | `rank_pct` | 建议显式 | [默认] | 截面标准化 | 用于分组排序 |
| `neutralize_industry` | `false` | `false` | 建议显式 | SPEC.4 | 不在 backtest 层重复中性化 | 中性化已在因子定义内完成 |
| `exclude_untradeable` | `false` | `true` | 非默认时必填 | [假设] | 不额外剔除可交易池 | 原文未提及交易性过滤; 停牌自然由成交额逻辑处理 |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | `ricequant_cn_eq_stock_quote_1d_close` | 建议显式 | SPEC.5 | 收益计算价格 | r3 使用 ricequant 未复权 close |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 默认显式 | [r3 多头累计审计修正] | 回测收益评价使用复权 close | K 线形态输入仍由 factor.py 显式依赖原始 OHLC / prev_close |

### 7.3 legacy 参数换算记录

| 原报告写法 | 换算为 Backtest 参数 | 依据 | 备注 |
|---|---|---|---|
| 20 日收益 | `rebalance_period=20`, `entry_lag=1` | 📖 p11, p14; [假设] 次日建仓 | 不再写 legacy `horizons` |

---

## 8 Backtest预期

### 区间

- **回测起始**: 2014-01-01 📖 p7, p11
- **回测截止**: 2024-07-01 📖 p7, p11
- **频率**: 月度 📖 p11
- **股票池**: 全 A 📖 p11
- **分组数**: 10 📖 p11 "10 分组区分度良好"
- **预测窗口**: 20 日收益 📖 p11, p14

### 预期绩效 (复合 CSP, 全 A, 月度)

| 指标 | 预期值 | 容忍范围 | 溯源 |
|------|--------|---------|------|
| IC 均值 | 9.6% | 7% ~ 12% | 📖 p14 图表29 |
| ICIR | 4.13 | 3.0 ~ 5.0 | 📖 p14 图表29 |
| IC 胜率 | 92.8% | 85% ~ 98% | 📖 p14 图表29 |
| 多空年化收益 | 32.3% | 20% ~ 40% | 📖 p14 图表29 |
| 多头年化超额 | 11.5% | 7% ~ 15% | 📖 p14 图表29 |

### 中间验证锚点

| 锚点 | 描述 | 指标 | 预期值 | 容忍范围 | 溯源 |
|------|------|------|--------|---------|------|
| A1 | 基础CSP全样本IC | IC均值 | 4.5% | 3%~6% | 📖 p11 图表22 |
| A2 | 基础CSP全样本ICIR | ICIR | 2.97 | 2.0~4.0 | 📖 p11 图表22 |
| A3 | 基础CSP全样本IC胜率 | IC胜率 | 84.8% | 75%~92% | 📖 p11 图表22 |
| A4 | 基础CSP全样本多空 | 多空年化 | 17.0% | 12%~22% | 📖 p11 图表22 |
| A5 | 基础CSP全样本多头超额 | 多头年化超额 | 7.4% | 5%~10% | 📖 p11 图表22 |
| A6 | 基础CSP 2014多空 | 多空收益 | 17.5% | — | 📖 p11 图表22 |
| A7 | 基础CSP 2015多空 | 多空收益 | 60.2% | — | 📖 p11 图表22 |
| A8 | 基础CSP 2018多空 | 多空收益 | 12.6% | — | 📖 p11 图表22 |
| A9 | 基础CSP 2021多空 | 多空收益 | 23.7% | — | 📖 p11 图表22 |
| A10 | 复合CSP中证1000 IC | IC均值 | 9.0% | 7%~11% | 📖 p14 图表30 |
| A11 | 复合CSP国证2000 IC | IC均值 | 10.0% | 8%~12% | 📖 p14 图表30 |
| A12 | 形态前后两年绩效相关性 | 截面相关性均值 | ~25% | 15%~35% | 📖 p8 |

---

## 9 前视偏差清单

- [高] 形态 IR 训练使用未来 20 日收益: 训练窗口 `[T-776, T-20]`, 最晚样本 t=T-20, 其 20 日收益到 T, T 时刻已可观察, 不含 T 之后信息
- [高] close_{s,t+20} 在训练窗口中的使用: 严格限制 t+20 ≤ T 的样本才参与训练, 等价于 t ≤ T-20
- [低] MA20 成交额计算: 仅用过去 20 日数据, 不含当日
- [低] 行业分类变更时点: 使用 gild 中信一级 event_state_snapshot 通过 row-level as-of 取截面当日最新行业, 不提前应用未来变更
- [低] 流通市值中性化: 使用截面当日最新市值, 无前视
- [低] style_residual 标签截面回归: 训练标签回归用行业和市值均为样本 t 时刻截面值, 最终中性化用 T 时刻截面值, 无前视

---

## 历史经验

| 经验条目 | 类别 | 注入位置 | 建议 |
|---------|------|---------|------|
| (无匹配) | — | — | 经验库中无 K线形态 / CSP 相关条目。已有 `KLINE_CSP_PROXY` (standard/value/) 为简化代理版 (启发式评分, 非历史 IR 查表), 非忠实复现。 |
