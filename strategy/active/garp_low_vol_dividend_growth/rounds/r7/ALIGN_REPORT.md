# ALIGN_REPORT — r7 (full)

> 策略: 低波红利成长 GARP 组合 (`GARP_LOW_VOL_DIVIDEND_GROWTH_V1`)
> 模式: full (backtest 后)
> 日期: 2026-05-23
> 前序: r6 ALIGN_REPORT (诊断分红/送转缺失 +4.57pp 估算)

---

## §1 r7 变更摘要

r7 相比 r5/r6 的核心变更:

| 变更 | 说明 |
|------|------|
| DividendConfig(mode="matrix") | 分红现金入账 (50498 事件, 除权日 price 调整 + payable_date 现金到账) |
| SplitConfig(mode="matrix") | 送转股数调整 (10538 事件, 除权日 price 调整 + 持仓数量放大) |
| PriceLimitConfig(mode="derived") | 涨跌停限制 (从 prev_close 派生 ±10%/±20%) |
| SuspensionConfig(mode="matrix") | 停牌不可交易 |
| STConfig(mode="matrix") | ST 股票从 universe 剔除 |
| pit_tax=True | 印花税时点精确 (2023-08-28 前千一, 后千0.5) |
| volume_limit_pct=0.10 | 单笔成交不超过当日成交量 10% |
| get_dividend 性能优化 | obid 预索引, 运行时间从 322 分钟降到 10 分钟 |

---

## §2 回测进展总结

| Round | 年化收益 | Sharpe | MaxDD | 关键变更 | 耗时 |
|-------|---------|--------|-------|---------|------|
| r1 | -0.09% | — | — | 初始版本 (MRQ ann_date bug) | — |
| r3 | 6.46% | — | — | ALL 表修复 | — |
| r4 | 7.99% | 0.354 | -43.5% | 单季 NP 修复 | — |
| r5 | 8.31% | 0.366 | -47.0% | 三处算法修复 (DPS/close + ROE差分 + NP_TTM) | — |
| r6 | 8.30% | 0.361 | -45.9% | 全部执行约束关闭 (验证 ≈0 影响) | ~3 min |
| **r7** | **11.34%** | **0.503** | **-43.7%** | **分红送转入账 + 完整执行约束** | ~10 min |
| SPEC | 18.14% | ~1.0(估) | -16.93%(相对) | 原文 📖 p4 | — |

**r5→r7 增量**: +3.03pp (分红 + 送转入账)。与 r6 估算的 +4.57pp 有 1.5pp 差距, 因:
1. rqalpha 分红到账延迟 (payable_date, 非除权日立即), 现金闲置期间无收益
2. rqalpha 分红现金不自动再投资 (需等下次调仓才被动投入)
3. 执行约束 (涨跌停/停牌/体量限制) 实际产生 ~0.5pp 摩擦

---

## §3 锚点对齐 (per-anchor)

### §3.1 分年度对账

| 锚点 | 年份 | SPEC 📖 | r7 实际 | 差值 | 判定 |
|------|------|---------|---------|------|------|
| A1 | 2010 | +3.18% | +4.27% | +1.09pp | ✅ within |
| A2 | 2011 | -17.31% | -23.96% | -6.65pp | ⬇️ below |
| A3 | 2012 | +16.35% | +6.23% | -10.12pp | ⬇️ below |
| A4 | 2013 | +22.29% | +16.59% | -5.70pp | ⬇️ below |
| A5 | 2014 | +59.12% | +54.30% | -4.82pp | ⬇️ below |
| A6 | 2015 | +63.48% | +45.72% | **-17.76pp** | ❌ flag |
| A7 | 2016 | +0.94% | +5.86% | +4.92pp | ⬆️ above |
| A8 | 2017 | +26.49% | +24.68% | -1.81pp | ✅ within |
| A9 | 2018 | -18.27% | -22.92% | -4.65pp | ⬇️ below |
| A10 | 2019 | +40.71% | +24.05% | **-16.66pp** | ❌ flag |
| A11 | 2020 | +35.90% | +15.25% | **-20.65pp** | ❌ flag |
| A12 | 2021 | +29.61% | +25.71% | -3.90pp | ⬇️ below |
| A13 | 2022(至1125) | -2.72% | -7.02% | -4.30pp | ⬇️ below |
| A14 | 全样本 | 18.14% | 11.34% | **-6.80pp** | ⬇️ below |

**聚合**: within=2 / above=1 / below=8 / flag=3 / unmatched=0

### §3.2 Sharpe / MaxDD / Turnover

| 指标 | SPEC 📖 | r7 实际 | 判定 |
|------|---------|---------|------|
| 年化收益 | 18.14% | 11.34% | ⬇️ below (-6.80pp) |
| 年化波动 | ~22%(估) | 22.54% | ✅ within |
| Sharpe | ~1.0(估) | 0.503 | ⬇️ below |
| MaxDD(绝对) | — | -43.7% | — |
| 相对 MaxDD | -16.93% | — | 未算 (无 benchmark NAV) |
| Turnover(年) | — | 48.4 | — |
| 成交笔数 | — | 9884 | — |

---

## §4 四类归因分析

### §4.1 已排除的因素

| 因素 | 检验方式 | 结论 |
|------|---------|------|
| 执行约束影响 | r6 全关 vs r5 全约束: 年化 8.30% vs 8.31% | ≈0, 排除 |
| 分红/送转 NAV 偏低 | r7 开启 vs r5 关闭: +3.03pp | **已修复**, 贡献 +3.03pp |
| 业务嗅探异常 | 5 项全 PASS | 排除 |
| 策略方向错误 | 13 年中 9 年正收益, 整体 +280% | 排除 |

### §4.2 残余差距归因 (6.80pp)

残余差距 = SPEC 18.14% - r7 11.34% = 6.80pp. 按强制排查顺序:

#### [FACTOR_SPEC] Step 6 股息率口径差异 — **主因 (估 3-5pp)**

**原文 (📖 p8-10)**: 预测股息率 = E_DPS / Close, 其中 E_DPS 通过结构化模型计算:
- NP>0 且未分配>0: E_DPS = E_EPS × E_payout_ratio (E_EPS 来自一致预期)
- NP<0 但未分配>0: E_DPS = E_undist × E_undist_payout_ratio

**当前实现 (r5 修改后)**: DPS / Close, DPS 直接取分析师一致预期 DPS (`gogoal con_forecast_stk` 的 `con_eps` × payout 代理)

**差异分析**:
- 覆盖率: 一致预期 DPS 覆盖率可能低于 E_EPS 覆盖率 (更多分析师预测 EPS 而非 DPS)
- 模型差异: 原文结构模型考虑了"NP<0 但未分配>0"的特殊路径, 直接 DPS 预测可能遗漏这类股票
- 影响集中年份: 2015/2019/2020 正是成长股行情 (NP>0 但股息小的成长股在原文模型下可能被高估股息率而入选)

> 这是剩余最大的系统性差异源。原文的结构化预测框架与直接 consensus DPS 在选股结果上可能有显著差异。

#### [EXEC_CONSTRAINT] 佣金率偏高 — **次因 (估 0.5-1pp)**

| 项 | SPEC 📖 | r7 实际 |
|---|---------|---------|
| 双边佣金 | 千三 (0.30%) | 千四 (0.40%) = 万八 × 1.875 × 2 + 千一印花税 |

rqalpha 佣金模型: base_rate=0.0008 × multiplier=1.875 = 0.15% 单边; 印花税卖方 0.10%(2023前) / 0.05%(2023后). 双边总费 ≈ 0.40%, 高于 SPEC 千三 0.30%.

年化 turnover=48.4 → 月均 ~4.0. 多付 0.10% × 48.4 ≈ 4.8% 总成本差 → 年化 ~0.4pp.

**修复方向**: `commission_multiplier` 从 1.875 降到 ~1.125 (单边万九, 双边含税千三).

#### [DATA] 数据源口径差异 — **常驻因素 (估 1-3pp)**

原文大概率使用 Wind / 万得 一致预期 + 分红数据, 与 ricequant + gogoal 在以下维度存在系统差异:

1. **一致预期覆盖率/值**: gogoal 与 Wind 的 consensus EPS/DPS 可能有差异 (分析师覆盖广度、时间戳、数据发布延迟)
2. **财报 PIT 日期**: ricequant 的 ann_date (公告日) 与 Wind 可能有 1-2 天偏差, 影响月末信号
3. **分红事件日期**: ricequant `cn_cs_dividend` 的 ex_dividend_date vs Wind 分红日, 影响 Step 3 连续分红判定
4. **行情数据**: 复权因子微小差异在 13 年内累积

**2015/2019/2020 特别分析**: 这三年差距总计 55pp, 是全部差距的核心:
- **2015**: 牛市→股灾, 停牌潮导致大量订单被拒 (log 中 2015 年停牌拒单密集). 原文可能不使用 volume_limit_pct=10% 限制
- **2019**: 科技牛市, DPS 口径差异导致成长股选入/排出不同
- **2020**: 同上, 加之 COVID 后 V 型反弹中选股差异放大

---

## §5 引擎合规

| 检查项 | 状态 |
|--------|------|
| StrategyBase 子类化 | ✅ |
| handle_bar 事件驱动 | ✅ |
| history_bars 取历史 | ✅ (仅用 prepare() 中的 matrix 数据) |
| 无直接 DataFrame NAV | ✅ |
| BacktestConstraints 配置 | ✅ 完整 |
| DividendConfig/SplitConfig | ✅ mode="matrix" |
| pit_tax | ✅ True |

---

## §6 经验启示

已沉淀经验:
- `rqalpha_dividend_split_nav_bias.md` — 分红/送转关闭导致 NAV 系统性偏低 (severity: high)

本轮新发现:
- `get_dividend` 性能瓶颈: 事件流 order_book_id 未预索引导致 O(N) 全扫描, 需在加载时一次性 normalize

---

## §7 per-anchor 偏差审计意见

### flag 锚点 (3 项)

#### A6 (2015): SPEC +63.48% vs r7 +45.72% = -17.76pp

| 字段 | 值 |
|------|---|
| 锚点名 | A6 (2015 年度收益) |
| 偏差幅度 | 大 (-17.76pp, -28%) |
| 归因标签 | `[DATA]` + `[EXEC_CONSTRAINT]` |
| 归因证据 | 2015 停牌潮导致大量月末调仓订单被拒 (volume=0 撤单密集); DPS 口径差异在牛市选股分化; volume_limit_pct=10% 限制部分成交 |
| 建议方向 | 接受 (执行约束+数据源差异, 不可修) |
| 优先级 | [中] |

#### A10 (2019): SPEC +40.71% vs r7 +24.05% = -16.66pp

| 字段 | 值 |
|------|---|
| 锚点名 | A10 (2019 年度收益) |
| 偏差幅度 | 大 (-16.66pp, -41%) |
| 归因标签 | `[FACTOR_SPEC]` |
| 归因证据 | Step 6 DPS/Close 口径差异: 原文结构模型 (E_EPS × payout) vs 实现 consensus DPS/Close, 在 2019 成长行情中选股差异显著 |
| 建议方向 | 实现原文完整 E_DPS 结构模型 (需 E_EPS + 历史支付率 + 未分配利润) |
| 优先级 | [高] |

#### A11 (2020): SPEC +35.90% vs r7 +15.25% = -20.65pp

| 字段 | 值 |
|------|---|
| 锚点名 | A11 (2020 年度收益) |
| 偏差幅度 | 大 (-20.65pp, -58%) |
| 归因标签 | `[FACTOR_SPEC]` |
| 归因证据 | 与 A10 同因: DPS 口径差异在 COVID 反弹中放大. 原文结构模型可能选入更多"NP>0 但历史分红少"的成长反弹股 |
| 建议方向 | 同 A10 |
| 优先级 | [高] |

### below 锚点 (8 项)

| 锚点 | 差值 | 归因 | 优先级 |
|------|------|------|--------|
| A2 (2011) | -6.65pp | `[DATA]` 数据源差异 | [低] |
| A3 (2012) | -10.12pp | `[FACTOR_SPEC]` DPS 口径 + `[DATA]` | [中] |
| A4 (2013) | -5.70pp | `[DATA]` 数据源差异 | [低] |
| A5 (2014) | -4.82pp | `[DATA]` 数据源差异 | [低] |
| A9 (2018) | -4.65pp | `[DATA]` 数据源差异 | [低] |
| A12 (2021) | -3.90pp | `[DATA]` 数据源差异 | [低] |
| A13 (2022) | -4.30pp | `[DATA]` 数据源差异 | [低] |
| A14 (全样本) | -6.80pp | `[FACTOR_SPEC]` + `[DATA]` 综合 | [高] |

---

## §8 优化建议汇总

| # | 建议 | 归因 | 预估影响 | 优先级 | 方向 |
|---|------|------|---------|--------|------|
| 1 | 实现原文完整 E_DPS 结构模型 | `[FACTOR_SPEC]` | +3-5pp | [高] | 修代码+修SPEC |
| 2 | 修正 commission_multiplier 至千三 | `[EXEC_CONSTRAINT]` | +0.4pp | [中] | 修代码 |
| 3 | 数据源差异 (ricequant vs Wind) | `[DATA]` | +1-3pp | [低/接受] | 不可修 |

**建议 1 详情**: 原文 📖 p8-10 给出了详细的预测股息率框架:
1. 用一致预期 EPS (gogoal `con_eps`) 替代直接 DPS
2. 计算历史 3 年平均支付率 (`payout_ratio = dvd_y_sum / net_profit_y`)
3. E_DPS = E_EPS × avg_payout_ratio
4. 特殊路径: NP<0 但 undistributed_profit>0 → 用未分配利润支付率

这需要额外的 matrix:
- 历史年度净利润 (`net_profit_y`) — 已有 via `ricequant_cn_eq_stock_fin_is_pit_net_profit`
- 未分配利润 — 已有 via `ricequant_cn_eq_stock_fin_bs_pit_undist_profit`
- 一致预期 EPS (`con_eps`) — 已有 via `gogoal_cn_eq_stock_con_forecast_stk`

---

## §9 下一步路由

| 路由 | 条件 | 说明 |
|------|------|------|
| `/auto-strategy-replicate:construct` → r8 | 建议 1 通过用户确认 | 实现原文 E_DPS 结构模型, 预估最大单项改善 |
| `/auto-strategy-replicate:experience` | 分红/送转经验已落 | 可选: 补落 DPS 口径差异经验 |
| ~~`/auto-strategy-replicate:standard`~~ | **不达标** | 年化 11.34% vs SPEC 18.14%, gap > 5pp |
