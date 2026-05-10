# cn_eq_stock_blocktrade_1d — 字段索引

**数据源**: LC_BlockTrading (table_id=3655, 分类 136)
**数据范围**: 2002-03-19 至今，日更新
**主键**: (secu_code, trading_day, serial_number)
**分区**: 按年 `{year}.parquet`
**缓存路径**: `.cache/gild/cn_eq_stock_blocktrade_1d/`

## 字段说明

| 字段名 | 类型 | 说明 |
|--------|------|------|
| secu_code | str | 证券代码 (纯数字, 如 600519) |
| secu_abbr | str | 证券简称 |
| exchange | str | 交易所 (SH/SZ/BJ) |
| trading_day | date | 交易日期 |
| serial_number | Int64 | 序号 (同日同股多笔大宗交易编号) |
| trading_type | Int64 | 大宗交易方式代码 (1=协议 2=盘后定价) |
| trading_type_name | str | 大宗交易方式名称 |
| turnover_price | float | 成交价格(元) |
| turnover_value | float | 成交金额(元) |
| turnover_volume | float | 成交量(股) |
| pre_close_discount_rate | float | 相对昨收折价率(%) = [1-(成交价/前收盘)]*100 |
| close_discount_rate | float | 相对收盘折价率(%) = [1-(成交价/当日收盘)]*100 |
| turnover_value_ratio | float | 成交额占比(%) — 沪深: 当笔/当日大宗总额; 北交所: 当笔/总成交额 |
| buy_sales_dept | str | 买入营业部名称 |
| buy_bo_code | Int64 | 买入营业部编号 (关联 LC_InstiArchive.CompanyCode) |
| sell_sales_dept | str | 卖出营业部名称 |
| sell_bo_code | Int64 | 卖出营业部编号 |
| if_exclusive_trading | Int64 | 是否为专场 (1=是 2=否) |

## 折价率说明

- **pre_close_discount_rate > 0**: 成交价低于昨收 (折价)
- **pre_close_discount_rate < 0**: 成交价高于昨收 (溢价)
- 此字段常用于判断大宗交易的折价/溢价幅度，折价率高通常意味着机构急于减仓
