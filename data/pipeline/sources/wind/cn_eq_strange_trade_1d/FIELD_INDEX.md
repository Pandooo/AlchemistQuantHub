# cn_eq_strange_trade_1d — 字段索引

来源: Wind ASHARESTRANGETRADE
缓存: `.cache/wind/cn_eq_strange_trade_1d/{year}.parquet`
分区键: `s_strange_enddate` 年度
主键: `(wind_code, s_strange_enddate, s_strange_tradername, s_variant_type)`
状态: 待搬运 (管线代码就绪, 需用户在 Wind Oracle 环境执行 wind_export.py)

## 核心字段

| 列名 | 类型 | 说明 |
|------|------|------|
| wind_code | string | Wind 代码 (600519.SH) |
| s_strange_bgdate | date | 异动起始日 |
| s_strange_enddate | date | 异动截止日 (分区键) |
| s_strange_range | float64 | 区间涨跌幅 (%) |
| s_strange_volume | float64 | 区间总成交量 **(万股, 非手)** |
| s_strange_amount | float64 | 区间总成交金额 |
| s_strange_tradername | string | 营业部名称 |
| s_strange_traderamount | float64 | 营业部买卖净额 |
| s_strange_buyamount | float64 | 营业部买入金额 (元) |
| s_strange_sellamount | float64 | 营业部卖出金额 (元) |
| s_variant_type | string | 异动类型码 (枚举待整理, 见 known_limits.md) |

## 待整理

- **S_VARIANT_TYPE 枚举**: Wind references/ 下无预缓存映射表。
  需搬运后运行 `cli recognize` 查看实际枚举值，然后手工补充到此处。
  典型预期值 (未验证): 涨幅偏离值异常 / 换手率偏离值异常 / 量比偏离值异常 / 大单差异股 等。
