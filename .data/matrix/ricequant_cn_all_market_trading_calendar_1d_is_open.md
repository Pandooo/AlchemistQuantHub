# ricequant_cn_all_market_trading_calendar_1d_is_open

> 上游: [[raw/ricequant/trading_calendar/README|trading_calendar]]

## 1. 来源信息
- matrix 来源: ricequant.rqdatac.get_trading_dates(market=cn/hk)
- 数据变形描述: OTV: 按 market 拆分交易日历, trading_date 同时作为 ann_date 与 biz_date, is_open=1 表示该市场开市
- 初始化时间: 2026-05-29
- 更新时间: 2026-05-29
- 初始化用户: codex
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/trading_calendar/README|trading_calendar]]
- raw 字段: market, trading_date
- 提取片段: RawCatalog rq_trading_calendar -> filter market -> add is_open=1 -> OTV pivot(trading_date, market, is_open)

## 3. 使用限制 + 数据局限
- 适用范围: 中国内地全市场交易日历
- 时间范围: 1990-12-19 - 2026-12-31
- 复权方式: 不适用
- 频率: 1d
- 已知局限: 仅包含交易日期, 不包含日内交易时段; 未来日期来自交易所已公布安排, 可能因临时休市调整而需要重建

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)
