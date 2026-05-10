# cn_eq_index_capflow_1d — 已知限制

## 数据覆盖限制

1. **市场覆盖**: 仅含沪深二级市场现货交易资金流，**不含北京证券交易所**和大宗交易产生的资金流向
2. **历史起点**: 2010年4月，最早行 2010-04-xx（聚源字典标注"2010年4月至今"）
3. **港通字段空值**:
   - `hk_holdratio` / `hk_stock_change_rd` / `hk_mv_change_rd` 在 2014-11-17 (沪港通开通) 之前为空
   - 深股通（深市成分指数）在 2016-12-05 之前为空
4. **中证1000 起始**: 000852 编制自 2014-12-25，此前无数据

## SQL 设计说明

- IndexCode (聚源内码) JOIN SecuMain.InnerCode 获取 SecuCode
- SecuCategory=4 确保只取指数证券类别
- 目标指数硬编码 IN ('000985','000300','000905','000852')，如需扩充修改 SQL

## 增量更新策略

- `--incremental` 模式下自动转为 `TradingDay >= SYSDATE - N`
- 全量初次搬运: `python3 gild_export.py --only idx_capflow --year-start 2010`
- 日常增量: `python3 gild_export.py --only idx_capflow --incremental -i 10`
