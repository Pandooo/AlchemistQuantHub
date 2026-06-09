# 数据质量检测报告

> 时间: 2026-05-26 10:31:29 | 模式: incremental | 范围: rq_cn_cs_factor_valuation_1d

## 总评

| 数据源 | 检查项 | 状态 | 说明 |
|--------|--------|------|------|
| rq_cn_cs_factor_valuation_1d | 资产数量变化 | PASS | 资产数量稳定 (最新 5,207) |
| rq_cn_cs_factor_valuation_1d | 指标数量变化 | FAIL | 最新期减少 6 个指标: pe_ratio_ttm, pb_ratio_lyr, ps_ratio_ttm, market_cap, a_share_market_val |
| rq_cn_cs_factor_valuation_1d | 重复记录 | PASS | 无重复记录 |

**通过: 2/3 | 警告: 0/3 | 失败: 1/3**

---

## 详情

### rq_cn_cs_factor_valuation_1d — [d] 指标数量变化

| 日期 | 非空列数 | 变化 | 空列 |
|------|---------|------|------|
| 20260520 | 7 | - | - |
| 20260521 | 7 | +0 | - |
| 20260522 | 7 | +0 | - |
| 20260525 | 7 | +0 | - |
| 20260526 | 1 | -6 | pe_ratio_ttm, pb_ratio_lyr, ps_ratio_ttm (+3) |
