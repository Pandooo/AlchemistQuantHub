# wind_cn_eq_stock_profitnotice_firstann_event

> 上游: [[raw/wind/cn_eq_stock_profitnotice/README|cn_eq_stock_profitnotice]]

## 1. 来源信息
- matrix 来源: wind.cn_eq_stock_profitnotice — AShareProfitNotice announcement event
- 数据变形描述: OTV sparse announcement event: s_profitnotice_firstanndate x wind_code -> 1
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v1 (更新原因: legacy_single_factors_daily AOG strict Wind event source)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_profitnotice/README|cn_eq_stock_profitnotice]]
- raw 字段: wind_code, s_profitnotice_firstanndate
- 提取片段: drop duplicate wind_code/s_profitnotice_firstanndate; set event=1.0

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 2026-01-10 - 2026-06-04
- 复权方式: 不复权
- 频率: sparse_event
- 已知局限: 使用 S_PROFITNOTICE_FIRSTANNDATE 作为旧版 AOG 业绩预告事件日; 当前本地 raw 只含已落地年度分区; 消费侧负责处理覆盖水位

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)
