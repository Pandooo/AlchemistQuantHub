# Construct Log - TEAM行业轮动三策略复现

- round: r1
- phase: construct
- status: PASS
- plugin: auto-strategy-replicate
- strategy file: `exploration/strategy.py`
- SPEC: `SPEC.md`

## 1. MA/EMA 参数搜索

原文 p10/p14 未披露财报 EMA span 与分析师 MA window。按用户授权，construct 阶段只使用原文中间结果锚点定参，不使用年化收益、Sharpe、回撤等终态绩效。

搜索锚点:
- p36 “各行业最新指标（按截面排名标准化至0~28）”
- 对齐字段: 财报景气度、分析师景气指数、分析师景气指数_zscore、综合景气度
- 截面日期: 2026-05-22 附近，PIT 取 `<= 2026-05-22` 的最新可见矩阵截面

搜索结果:

| 参数 | 搜索空间 | 选定值 | 依据 |
|---|---:|---:|---|
| `financial_ema_span` | 1-24 | 15 | p36 中间排名 MAE 最小组合之一 |
| `analyst_ma_window` | 1-12 | 7 | 分析师景气指数 Spearman 约 0.913 |

最佳组合中间误差:

| 指标 | MAE | Spearman |
|---|---:|---:|
| financial | 7.6071 | 0.3231 |
| analyst | 2.7143 | 0.9130 |
| analyst_z | 5.2143 | 0.6563 |
| composite | 6.0000 | 0.5140 |
| objective mean | 5.3839 | - |

审计说明:
- 分析师 MA7 与 p36 中间排名较一致。
- 财报 EMA15 只是当前可观测中间锚点下的最优组合，财报排名误差仍偏高；后续 full align 需要优先审查 RiceQuant/Wind 财报口径、业绩快报/预告覆盖与“环比”实现差异。
- 已生成并注册 GoGoal MA7 后缀矩阵，策略二主输入改为 `gogoal_cn_eq_industry_analyst_monthly_diffusion_weighted_ma7` 与 `gogoal_cn_eq_industry_analyst_monthly_roe_fttm_weighted_ma7`。

## 2. 静态检查

| 检查 | 结果 |
|---|---|
| `validate_spec.py` | PASS, FAIL=0, WARN=0 |
| `post_spec_check.py` | PASS, FAIL=0, WARN=0 |
| `py_compile exploration/strategy.py` | PASS |
| `load_strategy_classes` | PASS, 3 classes |
| forbidden runtime reads | PASS, no `pd.read_parquet`, no `if __name__ == "__main__"` |

StrategyBase 类:
- `Strategy` -> `TEAM_HIGH_PROSPERITY_TREND_CROWD_V1`
- `TeamFundLeadingIndustryStrategy` -> `TEAM_FUND_LEADING_INDUSTRY_V1`
- `TeamTrendCrowdFundamentalStrategy` -> `TEAM_TREND_CROWD_FUNDAMENTAL_V1`

## 3. 数据 dry-load

主策略 `prepare()` dry-load:

| panel | shape | range | non-null |
|---|---:|---|---:|
| `_trend_panel` | 5191 x 30 | 2005-01-04 to 2026-05-22 | 145081 |
| `_crowd_panel` | 5191 x 30 | 2005-01-04 to 2026-05-22 | 108059 |
| `_financial_panel` | 5191 x 30 | 2005-01-04 to 2026-05-22 | 149701 |
| `_composite_panel` | 5191 x 30 | 2005-01-04 to 2026-05-22 | 137269 |
| `_fund_panel` | 5191 x 30 | 2005-01-04 to 2026-05-22 | 148942 |

最新综合景气截面非空行业数: 30。

## 4. Checkpoints

### CP1 - short smoke

| strategy_code | window | portfolio_rows | trades | nav_end | status |
|---|---|---:|---:|---:|---|
| `TEAM_TREND_CROWD_FUNDAMENTAL_V1` | 2012-03-01 to 2012-03-16 | 12 | 4 | 0.992295 | PASS |
| `TEAM_HIGH_PROSPERITY_TREND_CROWD_V1` | 2012-03-01 to 2012-03-16 | 12 | 7 | 1.001624 | PASS |
| `TEAM_FUND_LEADING_INDUSTRY_V1` | 2013-01-01 to 2013-01-18 | 11 | 3 | 1.034220 | PASS |

### CP2 - full range optimistic

| strategy_code | window | portfolio_rows | trades | nav_end | duration_ms | status |
|---|---|---:|---:|---:|---:|---|
| `TEAM_TREND_CROWD_FUNDAMENTAL_V1` | 2012-03-01 to 2026-05-22 | 3454 | 934 | 3.720185 | 12717 | PASS |
| `TEAM_HIGH_PROSPERITY_TREND_CROWD_V1` | 2012-03-01 to 2026-05-22 | 3454 | 1476 | 4.664004 | 10746 | PASS |
| `TEAM_FUND_LEADING_INDUSTRY_V1` | 2013-01-01 to 2026-05-22 | 3247 | 429 | 1.814502 | 10579 | PASS |

### CP3 - SPEC default constraints

| strategy_code | window | portfolio_rows | trades | nav_end | duration_ms | status |
|---|---|---:|---:|---:|---:|---|
| `TEAM_TREND_CROWD_FUNDAMENTAL_V1` | 2012-03-01 to 2026-05-22 | 3454 | 934 | 3.720185 | 11376 | PASS |
| `TEAM_HIGH_PROSPERITY_TREND_CROWD_V1` | 2012-03-01 to 2026-05-22 | 3454 | 1476 | 4.664004 | 13054 | PASS |
| `TEAM_FUND_LEADING_INDUSTRY_V1` | 2013-01-01 to 2026-05-22 | 3247 | 429 | 1.814502 | 17269 | PASS |

## 5. Data Warnings

Construct 阶段出现以下 MatrixAdapter 时间一致性警告，未阻塞当前区间回测:
- `ricequant_cn_eq_stock_turnover_1d_month`: raw watermark 2026-06-02 > matrix watermark 2026-06-01。
- `gild_cn_eq_industry_fund_portfolio_quarterly_t_leading_score`: `.data/raw/gild/cn_fund_portfolio` mtime > matrix mtime。

处理意见:
- 当前报告回测终点为 2026-05-22，两个 warning 不影响已跑区间覆盖。
- full align 若出现拥挤度或基金策略锚点偏差，优先运行 data-pipeline-update 刷新对应 matrix 后复测。

## 6. Next

- 进入 `/auto-strategy-replicate:backtest`，生成标准 backtest artifacts。
- backtest 后必须执行 full align，对 p11/p16/p25-p26 终态锚点与 p36 中间指标锚点做偏差归因。
