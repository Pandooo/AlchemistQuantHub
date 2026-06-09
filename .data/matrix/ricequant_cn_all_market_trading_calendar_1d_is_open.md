# ricequant_cn_all_market_trading_calendar_1d_is_open

> 上游: [[raw/ricequant/trading_calendar/README|trading_calendar]]

## 1. 来源信息
- matrix 来源: ricequant.get_trading_dates — trading_calendar
- matrix 类型: source_normalized
- 数据变形描述: market trading_date list -> MultiIndex(ann_date=biz_date=trading_date) x market is_open
- 派生公式: source_normalized: raw trading_calendar rows list open trading dates; matrix converts row existence for the requested market into is_open=1.0.
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v2 (更新原因: 补齐 FactorRunner 标准交易日历锚点)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/trading_calendar/README|trading_calendar]]
- raw 字段: market, trading_date
- 提取片段: quant_core.data.matrix.executor::_build_ricequant_trading_calendar_matrix

## 3. 使用限制 + 数据局限
- 适用范围: RiceQuant cn market trading days
- 时间范围: 1990-12-19 - 2026-12-31
- 复权方式: not applicable
- 频率: 1d
- 已知局限: raw 只列出开市日期；matrix 值 1.0 表示该 market 当日开市。; 不包含自然日闭市行，也不包含日内交易时段。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)
