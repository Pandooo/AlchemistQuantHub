---
matrix_schema:
  ann_date_col: trading_day
  biz_date_col: trading_day
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: trading_day
    biz_date: trading_day
    symbol: secu_code
---

# cn_eq_stock_toplist_1d — A 股龙虎榜营业部明细 (日频)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

A 股全市场龙虎榜营业部明细 (沪深京), 含异动类型、买卖金额、营业部信息, 已合并科创板增量字段。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | LC_7PercentChange (主) + LC_STIBOpTradInfo (LEFT JOIN 科创板增量) |
| 导出脚本 | gild_export.py (key=toplist_1d) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股 (SH/SZ/BJ) |
| 时间 | 1997 ~ 至今 |
| 频率 | 日频 (按营业部席位展开, 同日同股可多行) |

## 3. 数据组织形式

多记录 — 每只股票每日每个席位一行。serial_num=0 为汇总行, 1-5 为营业部明细。科创板 (688xxx) 增量字段通过 LEFT JOIN 附加, 非科创板为 NULL。

## 4. 主键与唯一性

业务主键: `(secu_code, trading_day, serial_num, abnormal_type, stat_type)`

## 5. 注意事项

1. 科创板增量字段 (abnormal_type_des / abnormal_value / net_buy_sum / total_buy_sum / total_sale_sum) 仅 688xxx 股票非空
2. stat_type 区分统计方式: 10=买卖/11=买入/13=卖出
3. investor_type 区分投资者类型: 1=自然人/4=机构/100=中小投资者
4. 早期 (1997-2005) 行数稀疏

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | ~2,290,000 (全量) |
| 列数 | 34 |
