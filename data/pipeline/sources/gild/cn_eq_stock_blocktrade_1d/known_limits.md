# cn_eq_stock_blocktrade_1d — 已知限制

1. **起始日期**: 2002-03-19，沪深大宗交易制度正式推出
2. **北交所**: 2021-11-15 后纳入，SecuMarket=81
3. **成交量单位**: VolumeUnit 字段固定为 2-股票(股)，已不输出此字段
4. **营业部名称变更**: 同一营业部历史上可能有多个名称，如需精确关联需结合 LC_NameHistorical
5. **北交所成交额占比算法不同**: 北交所 turnover_value_ratio = 当笔/当日总成交额（含大宗），与沪深算法不一致

## 增量更新策略

- 全量初次: `python3 gild_export.py --only blocktrade_1d --year-start 2002`
- 日常增量: `python3 gild_export.py --only blocktrade_1d --incremental -i 10`
