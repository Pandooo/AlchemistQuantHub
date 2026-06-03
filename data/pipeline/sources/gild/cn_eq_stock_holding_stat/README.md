# cn_eq_stock_holding_stat — 股东持股统计 matrix 管线

## 概述

从 `.data/raw/gild/cn_eq_stock_holding_stat/` 聚源 `LC_StockHoldingSt` raw 构建 A 股股东持股统计字段 matrix。

当前入口生成 QFII 字段族:

- `.data/matrix/gild_cn_eq_stock_holding_stat_qfiiholdings.parquet`
- `.data/matrix/gild_cn_eq_stock_holding_stat_qfiiholdingsa.parquet`
- `.data/matrix/gild_cn_eq_stock_holding_stat_qfiiholdingst.parquet`
- `.data/matrix/gild_cn_eq_stock_holding_stat_qfiiholdprop*.parquet`
- `.data/matrix/gild_cn_eq_stock_holding_stat_qfiihold*number*.parquet`

## 转换口径

1. 不在 matrix 层筛选股票池、回测区间或报告期。
2. 使用 `ann_date` 作为 PIT 可见日，`enddate` 作为业务报告期。
3. 同一 `(ann_date, enddate, secu_code)` 若存在多条更新，按 `source_jsid/jsid` 排序后保留最后一条。
4. matrix 只落供应商统计字段，不在此处乘价格或做日频前推；因子消费侧负责选择字段和计算逻辑。

## 使用

```bash
.venv/bin/python3 data/pipeline/sources/gild/cn_eq_stock_holding_stat/build_holding_stat_matrices.py --dry-run
.venv/bin/python3 data/pipeline/sources/gild/cn_eq_stock_holding_stat/build_holding_stat_matrices.py
```

## 已知限制

- 当前 raw 来源为 `LC_StockHoldingSt` 主表-only，`LC_STIBStockHoldingSt` 不可用，科创板 688/689 覆盖不完整。
- `QFII_MKTCAP` 旧名为“持仓金额”，但旧脚本没有乘价格；消费侧按旧事实源使用持股数量口径。
