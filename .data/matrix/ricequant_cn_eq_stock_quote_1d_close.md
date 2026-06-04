# ricequant_cn_eq_stock_quote_1d_close

> 上游: [[raw/ricequant/cn_cs_quote_1d/README|cn_cs_quote_1d]]

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_quote_1d - close
- matrix 类型: raw_direct
- 数据变形描述: OTV dual index (ann==biz=date); direct raw field pivot
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_quote_1d/README|cn_cs_quote_1d]]
- raw 字段: secu_code, date, close
- 提取片段: raw[['date','secu_code','close']].dropna(subset=['close']) -> pivot(ann=biz=date)

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 2000-01-04 - 2026-06-03
- 复权方式: 不复权
- 频率: 1d
- 已知局限: 米筐 OHLCV 早于 2000-01-04 不可获取；价格字段为未复权原始值。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)
