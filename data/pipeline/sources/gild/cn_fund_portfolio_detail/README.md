# cn_fund_portfolio_detail — 基金持仓明细全量 matrix 管线

## 概述

从 `.data/raw/gild/cn_fund_portfolio_detail/` 聚源 `MF_StockPortfolioDetail` raw 构建基金持仓明细全量 matrix。

当前入口生成:

- `.data/matrix/gild_cn_fund_portfolio_detail_ootv_long.parquet`

## 转换口径

1. 全量读取所有年度分区，不按基金类型、股票池、报告期或回测区间筛选。
2. 保留 raw 的全部 13 个本地字段；只把行索引整理为 `MultiIndex(ann_date=infopubldate, biz_date=reportdate)`。
3. 该数据是 OOTV-long 形态，保留基金维度、股票维度、投资类型、排名和原始数值字段。
4. 基金类型筛选、主动权益筛选、topN、聚合、季度均价乘法等全部在消费侧实现。

## 使用

```bash
.venv/bin/python3 data/pipeline/sources/gild/cn_fund_portfolio_detail/build_portfolio_detail_long_matrix.py --dry-run
.venv/bin/python3 data/pipeline/sources/gild/cn_fund_portfolio_detail/build_portfolio_detail_long_matrix.py
```

## 已知限制

- 这是长表型 matrix，不是传统宽表；基金 × 股票 × 序号的宽表约 950 万列，不可行。
- Q2/Q4 才有半年报/年报全持仓；Q1/Q3 前十大重仓需使用 `cn_fund_portfolio`。
- matrix 层不解释未披露股票为 0，也不做跨期前推。
