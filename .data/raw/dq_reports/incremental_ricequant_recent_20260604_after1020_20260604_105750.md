# 数据质量检测报告

> 时间: 2026-06-04 10:57:50 | 模式: incremental | 范围: ricequant_recent_20260604_after1020

## 总评

| 数据源 | 检查项 | 状态 | 说明 |
|--------|--------|------|------|
| rq_trading_calendar | 资产数量变化 | WARN | 环比下降 50.0% |
| rq_trading_calendar | 指标数量变化 | PASS | 指标数量稳定 (1 列) |
| rq_trading_calendar | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_margin_eligible | 资产数量变化 | WARN | 无法加载数据 |
| rq_cn_cs_margin_eligible | dq_exception | FAIL | DQ 执行异常: KeyError: None |
| rq_cn_cs_margin_stocks | 资产数量变化 | WARN | 无法加载数据 |
| rq_cn_cs_margin_stocks | dq_exception | FAIL | DQ 执行异常: KeyError: None |
| rq_cn_fund_nav | 资产数量变化 | FAIL | 最近期资产数下降 96.4% |
| rq_cn_fund_nav | 指标数量变化 | PASS | 指标数量稳定 (7 列) |
| rq_cn_fund_nav | 重复记录 | PASS | 无重复记录 |
| rq_cn_fut_dominant | 资产数量变化 | PASS | 资产数量稳定 (最新 90) |
| rq_cn_fut_dominant | 指标数量变化 | PASS | 指标数量稳定 (2 列) |
| rq_cn_fut_dominant | 重复记录 | PASS | 无重复记录 |
| rq_cn_fut_dominant_quote_1d | 资产数量变化 | PASS | 资产数量稳定 (最新 90) |
| rq_cn_fut_dominant_quote_1d | 指标数量变化 | PASS | 指标数量稳定 (16 列) |
| rq_cn_fut_dominant_quote_1d | 重复记录 | PASS | 无重复记录 |
| rq_cn_fut_ex_factor | 资产数量变化 | WARN | 无法加载数据 |
| rq_cn_fut_ex_factor | dq_exception | FAIL | DQ 执行异常: KeyError: 'date' |
| rq_cn_fut_roll_yield_1d | 资产数量变化 | PASS | 资产数量稳定 (最新 86) |
| rq_cn_fut_roll_yield_1d | 指标数量变化 | PASS | 指标数量稳定 (7 列) |
| rq_cn_fut_roll_yield_1d | 重复记录 | PASS | 无重复记录 |
| rq_cn_fut_warehouse | 资产数量变化 | PASS | 资产数量稳定 (最新 84) |
| rq_cn_fut_warehouse | 指标数量变化 | WARN | 最新期减少 1 个指标: deliverable |
| rq_cn_fut_warehouse | 重复记录 | PASS | 无重复记录 |
| rq_cn_fut_multiplier | 资产数量变化 | WARN | 环比下降 100.0% |
| rq_cn_fut_multiplier | 指标数量变化 | PASS | 指标数量稳定 (3 列) |
| rq_cn_fut_multiplier | 重复记录 | PASS | 无重复记录 |
| rq_cn_fut_dividend_point | 资产数量变化 | PASS | 资产数量稳定 (最新 16) |
| rq_cn_fut_dividend_point | 指标数量变化 | PASS | 指标数量稳定 (2 列) |
| rq_cn_fut_dividend_point | 重复记录 | PASS | 无重复记录 |
| rq_cn_fut_commission_margin | 资产数量变化 | WARN | 无法加载数据 |
| rq_cn_fut_commission_margin | dq_exception | FAIL | DQ 执行异常: KeyError: None |
| rq_cn_opt_quote_1d | 资产数量变化 | WARN | 环比下降 4.2% |
| rq_cn_opt_quote_1d | 指标数量变化 | PASS | 指标数量稳定 (16 列) |
| rq_cn_opt_quote_1d | 重复记录 | PASS | 无重复记录 |
| rq_cn_opt_property | 资产数量变化 | PASS | 资产数量稳定 (最新 1,210) |
| rq_cn_opt_property | 指标数量变化 | PASS | 指标数量稳定 (5 列) |
| rq_cn_opt_property | 重复记录 | FAIL | 检测到 5271332 条重复记录 (19420 组) |
| rq_cn_spot_quote_1d | 资产数量变化 | PASS | 资产数量稳定 (最新 16) |
| rq_cn_spot_quote_1d | 指标数量变化 | PASS | 指标数量稳定 (13 列) |
| rq_cn_spot_quote_1d | 重复记录 | PASS | 无重复记录 |
| rq_cn_risk_factor_exposure_1d | 资产数量变化 | WARN | 最近期资产数轻微下降 |
| rq_cn_risk_factor_exposure_1d | 指标数量变化 | PASS | 指标数量稳定 (43 列) |
| rq_cn_risk_factor_exposure_1d | 重复记录 | PASS | 无重复记录 |
| rq_cn_macro_yield_curve | 资产数量变化 | WARN | 无法加载数据 |
| rq_cn_macro_yield_curve | 指标数量变化 | PASS | 指标数量稳定 (17 列) |
| rq_cn_macro_yield_curve | 重复记录 | PASS | 无重复记录 |
| rq_cn_macro_shibor | 资产数量变化 | WARN | 无法加载数据 |
| rq_cn_macro_shibor | 指标数量变化 | PASS | 指标数量稳定 (8 列) |
| rq_cn_macro_shibor | 重复记录 | PASS | 无重复记录 |

**通过: 33/50 | 警告: 11/50 | 失败: 6/50**

---

## 详情

### rq_trading_calendar — [c] 资产数量变化

| 期 | 20261225 | 20261228 | 20261229 | 20261230 | 20261231 |
|---|---|---|---|---|---|
| Latest | 1 | 2 | 2 | 2 | 2 |
| MOM | 2 | 2 | 2 | 2 | 2 |
| YOY | 1 | 2 | 2 | 2 | 2 |

### rq_cn_fund_nav — [c] 资产数量变化

| 期 | 20260529 | 20260531 | 20260601 | 20260602 | 20260603 |
|---|---|---|---|---|---|
| Latest | 26,105 | 938 | 25,359 | 24,497 | 23,737 |
| MOM | 24,292 | 25,921 | 25,921 | 25,921 | 24,306 |
| YOY | 1,300 | 1,331 | 208 | 208 | 1,299 |

### rq_cn_fut_warehouse — [d] 指标数量变化

| 日期 | 非空列数 | 变化 | 空列 |
|------|---------|------|------|
| 20260528 | 7 | - | deliverable |
| 20260529 | 8 | +1 | - |
| 20260601 | 7 | -1 | deliverable |
| 20260602 | 7 | +0 | deliverable |
| 20260603 | 7 | +0 | deliverable |

### rq_cn_fut_multiplier — [c] 资产数量变化

| 期 | 20260529 | 20260601 | 20260602 | 20260603 | 20260604 |
|---|---|---|---|---|---|
| Latest | 0 | 0 | 0 | 0 | 0 |
| MOM | 91 | 91 | 91 | - | - |
| YOY | 82 | 82 | 82 | 82 | 82 |

### rq_cn_opt_quote_1d — [c] 资产数量变化

| 期 | 20260528 | 20260529 | 20260601 | 20260602 | 20260603 |
|---|---|---|---|---|---|
| Latest | 25,981 | 26,054 | 26,540 | 26,710 | 27,159 |
| MOM | 27,129 | 27,254 | 27,857 | 27,857 | 28,542 |
| YOY | 17,166 | 17,113 | 17,300 | 18,000 | 18,000 |

### rq_cn_opt_property — [e] 重复记录

重复记录: 5271332 条 (19420 组)

示例 (前 5 组):
| secu_code | 重复次数 |
|---|------|
| 10000001 | 112 |
| 10000002 | 112 |
| 10000003 | 112 |
| 10000004 | 112 |
| 10000005 | 112 |

### rq_cn_risk_factor_exposure_1d — [c] 资产数量变化

| 期 | 20260528 | 20260529 | 20260601 | 20260602 | 20260603 |
|---|---|---|---|---|---|
| Latest | 5,208 | 5,208 | 5,208 | 5,208 | 5,207 |
| MOM | 5,200 | 5,200 | 5,201 | 5,201 | 5,201 |
| YOY | 5,147 | 5,147 | 5,147 | 5,147 | 5,147 |
