# cn_eq_industry_financial_prosperity — TEAM 财报景气基础矩阵

## 概述

从 RiceQuant PIT 财报、财务快报、业绩预告和 Gild 中信一级行业归属构建 TEAM 行业轮动的财报景气基础指标。

当前脚本只生成原文财报景气的基础行业截面，不固化最终 EMA 平滑、4 周边际变化和截面排名参数:

- `.data/matrix/ricequant_cn_eq_industry_financial_monthly_roe_single_q.parquet`
- `.data/matrix/ricequant_cn_eq_industry_financial_monthly_net_profit_yoy_single_q.parquet`
- `.data/matrix/ricequant_cn_eq_industry_financial_monthly_revenue_yoy_single_q.parquet`
- `.data/matrix/ricequant_cn_eq_industry_financial_monthly_n_count.parquet`

## 转换口径

1. 正式财报使用 `cn_cs_fin/is/ALL` 和 `cn_cs_fin/bs/ALL`，按 `info_date <= signal_date` 的 PIT 语义。
2. 利润表累计值派生单季度营业收入和归母净利润；同比增速使用单季度值与上一年同季度单季度值比较。
3. 单季度 ROE 使用单季度归母净利润除以同报告期归母权益。
4. 财务快报可覆盖 ROE、净利润同比、营收同比。
5. 业绩预告只覆盖净利润同比，不能补 ROE 或营收同比。
6. 股票映射到行业使用 `gild_cn_eq_stock_industry_zx1_firstindustrycode`，行业列使用中信一级行业指数代码 `CI005001`-`CI005030`。
7. 行业内对股票值做 MAD 去极值后等权均值。

## 使用

```bash
.venv/bin/python3 data/pipeline/sources/ricequant/cn_eq_industry_financial_prosperity/build_financial_base_matrices.py --dry-run
.venv/bin/python3 data/pipeline/sources/ricequant/cn_eq_industry_financial_prosperity/build_financial_base_matrices.py
```

## 已知限制

- 报告只说明使用 EMA 平滑，未给 EMA 参数；本脚本不固化最终平滑参数。
- 业绩预告缺少 ROE 和营收字段，因此只更新净利润同比基础指标。
- RiceQuant ALL 口径保留多版本，但不提供 Wind/Gild 的公告类型分类；同一股票同一月末取当时最新可见值。
