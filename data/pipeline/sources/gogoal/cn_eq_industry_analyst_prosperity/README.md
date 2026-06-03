# cn_eq_industry_analyst_prosperity — TEAM 分析师景气基础矩阵

## 概述

从 GoGoal 底层卖方预测报告、报告作者、研究员准确度和 Gild 中信一级行业归属构建 TEAM 行业轮动策略的分析师景气基础矩阵。

当前入口生成:

- `.data/matrix/gogoal_cn_eq_industry_analyst_monthly_diffusion_equal.parquet`
- `.data/matrix/gogoal_cn_eq_industry_analyst_monthly_diffusion_weighted.parquet`
- `.data/matrix/gogoal_cn_eq_industry_analyst_monthly_roe_fttm_weighted.parquet`
- `.data/matrix/gogoal_cn_eq_industry_analyst_monthly_organ_n_count.parquet`

## 转换口径

1. 使用 `report` (`rpt_forecast_stk`) 的年度 `forecast_roe`、`forecast_np`，只取 `report_quarter=4`。
2. 同一月末只使用过去 4 个月内机构-股票-预测年度的最新报告。
3. 以 `forecast_np / forecast_roe` 反推预测权益，按整体法聚合机构-行业年度 ROE。
4. FY1/FY2 按月末所处季度线性折算为未来四季度 ROE_FTTM 近似。
5. 行业相对 ROE = 机构行业 ROE_FTTM - 机构全市场 ROE_FTTM。
6. 上调方向 = 行业相对 ROE 较上月提高。
7. 机构重要性 = 机构在该行业的覆盖股票数 / 该行业股票总数。
8. 预测准确性候选 = 主作者上一年 `author_acc_eval.star_rating_1ym / 5`，缺失回退作者年度均值，再缺失取 0.6。
9. 扩散指数 equal 版为 top 80% 覆盖机构中的上调机构占比；weighted 版用 `coverage_ratio * accuracy_score` 加权。

## 使用

```bash
.venv/bin/python3 data/pipeline/sources/gogoal/cn_eq_industry_analyst_prosperity/build_analyst_base_matrices.py --dry-run
.venv/bin/python3 data/pipeline/sources/gogoal/cn_eq_industry_analyst_prosperity/build_analyst_base_matrices.py
```

## 已知限制

- 研报没有披露机构重要性和准确性权重的精确公式；weighted 版是可审计候选实现，standard 策略采用前需用户确认。
- GoGoal `forecast_roe` 主要为年度预测，非逐季完整 FY1/FY2 明细；本脚本按 FY1/FY2 年度预测近似 ROE_FTTM。
- FY1/FY2 权重按月末季度线性折算，没有逐公司读取“已公布季报比例”。
