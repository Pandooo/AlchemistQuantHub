# gild_cn_eq_stock_price_limit_up_limit

> 上游: [[raw/gild/cn_eq_stock_price_limit/README|gild A 股涨跌停价]] · 下游: [[matrix/CATALOG|Matrix CATALOG]]

## 1. 来源信息
- matrix 来源: gild.cn_eq_stock_price_limit — up_limit
- 数据变形描述: OTV: pivot(trading_day x secu_code) -> up_limit
- 初始化时间: 2026-05-24
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v3 (更新原因: data-pipeline-update incremental overlap 10d)

## 2. raw 使用描述
- 来源 raw: .data/raw/gild/cn_eq_stock_price_limit/
- raw 字段: secu_code, trading_day, up_limit, exchange
- 提取片段: pivot(index=trading_day, columns=secu_code, values='up_limit')

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 2021-01-04 - 2026-06-04
- 复权方式: 不复权
- 频率: 1d
- 已知局限: 不含北交所; IPO 首日、复牌等场景 up_limit 可能为空; 行情类 ann_date=biz_date=trading_day

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- ricequant 行情 prev_close × (1 + pct_threshold) 可近似计算，但与官方涨停价存在四舍五入误差

### 4.2 同源其他可替代
- [[gild_cn_eq_stock_price_limit_down_limit|跌停价 matrix]] (同源 down_limit 字段)
