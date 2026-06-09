# 数据质量检测报告

> 时间: 2026-05-26 10:36:58 | 模式: incremental | 范围: rq_cn_cs_dividend_info

## 总评

| 数据源 | 检查项 | 状态 | 说明 |
|--------|--------|------|------|
| rq_cn_cs_dividend_info | 资产数量变化 | FAIL | 最近期资产数下降 88.9% |
| rq_cn_cs_dividend_info | 指标数量变化 | WARN | 最新期减少 1 个指标: ex_dividend_date, dividend_bonus_share, dividend_cash_before_tax |
| rq_cn_cs_dividend_info | 重复记录 | PASS | 无重复记录 |

**通过: 1/3 | 警告: 1/3 | 失败: 1/3**

---

## 详情

### rq_cn_cs_dividend_info — [c] 资产数量变化

| 期 | 20260116 | 20260317 | 20260331 | 20260410 | 20260415 |
|---|---|---|---|---|---|
| Latest | 1 | 1 | 9 | 1 | 1 |
| MOM | 1 | 1 | 1 | 1 | 1 |
| YOY | 1 | 1 | 13 | 13 | 1 |

### rq_cn_cs_dividend_info — [d] 指标数量变化

| 日期 | 非空列数 | 变化 | 空列 |
|------|---------|------|------|
| 20260116 | 8 | - | dividend_bonus_share, dividend_cash_before_tax |
| 20260317 | 7 | -1 | ex_dividend_date, dividend_bonus_share, dividend_cash_before_tax |
| 20260331 | 8 | +1 | dividend_bonus_share, dividend_transferred_share |
| 20260410 | 7 | -1 | ex_dividend_date, dividend_bonus_share, dividend_cash_before_tax |
| 20260415 | 7 | +0 | ex_dividend_date, dividend_bonus_share, dividend_cash_before_tax |
