# cn_eq_index_capflow_1d — 字段索引

**数据源**: Index_CapitalFlow (table_id=4219, 分类 238)
**覆盖指数**: 中证全指(000985) / 沪深300(000300) / 中证500(000905) / 中证1000(000852)
**数据范围**: 2010-04-01 至今
**主键**: (index_code, trading_day)
**分区**: 按年 `{year}.parquet`
**缓存路径**: `.cache/gild/cn_eq_index_capflow_1d/`

## 字段说明

| 字段名 | 类型 | 说明 | 备注 |
|--------|------|------|------|
| index_code | str | 指数代码 (如 000985) | SecuCode from SecuMain |
| index_name | str | 指数简称 | SecuAbbr from SecuMain |
| trading_day | date | 交易日期 | 主键之一 |
| buy_value_xl | float | 超大单买入金额(元) | 单笔>=100万 |
| sell_value_xl | float | 超大单卖出金额(元) | 单笔>=100万 |
| buy_value_l | float | 大单买入金额(元) | 单笔30~100万 |
| sell_value_l | float | 大单卖出金额(元) | |
| buy_value_m | float | 中单买入金额(元) | 单笔5~30万 |
| sell_value_m | float | 中单卖出金额(元) | |
| buy_value_s | float | 小单买入金额(元) | 单笔<5万 |
| sell_value_s | float | 小单卖出金额(元) | |
| buy_value_total | float | 总流入金额(元) | |
| sell_value_total | float | 总流出金额(元) | |
| net_buy_value | float | 净流入金额(元) | = 总流入 - 总流出 |
| net_buy_volume | float | 净流入量(股) | |
| finance_value | float | 融资余额(元) | |
| finance_buy_value | float | 融资买入额(元) | |
| finance_refund_value | float | 融资偿还额(元) | |
| security_value | float | 融券余额(元) | |
| hk_holdratio | float | 沪深港通持股比例(%) | 2014-11-17 前为空 |
| hk_stock_change_rd | float | 沪深港通持股日变动股数 | 2014-11-17 前为空 |
| hk_mv_change_rd | float | 沪深港通持股日变动市值(元) | 2014-11-17 前为空 |

## 分档定义 (资金流向)

- **超大单 (XL)**: 单笔成交金额 >= 100万元
- **大单 (L)**: 单笔成交金额 [30万, 100万)
- **中单 (M)**: 单笔成交金额 [5万, 30万)
- **小单 (S)**: 单笔成交金额 < 5万元

## 已知限制

- 仅含沪深二级市场，**不含北交所**和大宗交易
- HK 港通字段: 2014-11-17 沪港通开通前为空，2016-12-05 深港通开通前深市为空
- 中证1000(000852): 2014-12-25 起才有数据（指数发布时间）
