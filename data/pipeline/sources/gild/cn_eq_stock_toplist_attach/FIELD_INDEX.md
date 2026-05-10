# cn_eq_stock_toplist_attach — 字段索引

**状态**: PENDING — 字段待 ALL_TAB_COMMENTS 查询确认

**目标表名**: CS_StockFluctuAttach (推断) — 实际表名待确认
**数据范围**: 推断约 1997 至今 (与主表 LC_7PercentChange 同步)
**主键**: 待确认 (推断: secu_code + trading_day + type_code)
**分区**: 按年 `{year}.parquet`
**缓存路径**: `.cache/gild/cn_eq_stock_toplist_attach/`

## 预期字段 (基于科创板对应表 LC_STIBOpTradInfoAtta 推断)

| 字段名 | 类型 | 说明 |
|--------|------|------|
| secu_code | str | 证券代码 |
| secu_abbr | str | 证券简称 |
| exchange | str | 交易所 |
| trading_day | date | 交易日期 |
| type_code | Int64 | 完整异动类型代码 (多条，每条一行) |
| ... | ... | 其余字段待实际 schema 确认 |

## 参考: 科创板对应表字段 (LC_STIBOpTradInfoAtta)

科创板附表 tid=2469 字段结构可作为主板从表参考，待确认后对照更新。
