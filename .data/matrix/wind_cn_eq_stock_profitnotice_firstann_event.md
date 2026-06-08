# wind_cn_eq_stock_profitnotice_firstann_event

> 上游: [[raw/wind/cn_eq_stock_profitnotice/README|cn_eq_stock_profitnotice]]

## 1. 来源信息
- matrix 来源: wind.cn_eq_stock_profitnotice
- matrix 类型: raw_direct
- 数据变形描述: OTV event flag: ann=s_profitnotice_firstanndate, biz=s_profitnotice_period, value=1 for first profit notice announcement
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_profitnotice/README|cn_eq_stock_profitnotice]]
- raw 字段: wind_code, s_profitnotice_firstanndate, s_profitnotice_period
- 提取片段: add event=1; pivot(ann=s_profitnotice_firstanndate,biz=s_profitnotice_period)

## 3. 使用限制 + 数据局限
- 适用范围: Wind A 股业绩预告首次公告事件
- 时间范围: 2025-12-31 - 2026-12-31
- 复权方式: not applicable
- 频率: event/report_period
- 已知局限: 本地 raw 目前仅覆盖已导入年份；旧样本若缺历史 raw，该事件矩阵无法凭空补齐。该矩阵仅标识 Wind 预告首次公告事件, 不等价于 WHF `AShareNoticeNPMin` 的预告+快报+正式财报混合净利日切源。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- [[raw/ricequant/cn_cs_forecast/README|RQ cn_cs_forecast]]: A 股业绩预告 PIT 事件, 新研究优先源。

### 4.2 同源其他可替代
- (待 agent 补充)
