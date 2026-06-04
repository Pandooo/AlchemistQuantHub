# ricequant_cn_eq_stock_holder_number_share_holders

> 上游: [[raw/ricequant/cn_cs_holder_number/README|cn_cs_holder_number]]

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_holder_number (RQData)
- matrix 类型: raw_direct
- 数据变形描述: OTV PIT: pivot(ann=info_date, biz=end_date × secu_code) → share_holders; all raw fields rebuilt from full raw dataset
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v4 (更新原因: raw mtime stale rebuild)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_holder_number/README|cn_cs_holder_number]]
- raw 字段: secu_code, info_date, end_date, share_holders, a_share_holders, avg_circulation_share_holders, avg_share_holders, avg_a_share_holders
- 提取片段: raw[['secu_code','info_date','end_date','share_holders']].dropna(subset=['secu_code','info_date','end_date']) -> OTV PIT pivot

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 2003-12-31 - 2026-06-01
- 复权方式: 不复权
- 频率: irregular disclosure / PIT
- 已知局限: 披露频率不固定; ann_date=info_date, biz_date=end_date, 禁止使用 end_date 回填到公告日前; 季度变化类因子必须 preserve_pit_history=True 后按 biz_date report_period 序列计算 last_n_q

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/ricequant_cn_eq_stock_holder_number_avg_a_share_holders|ricequant_cn_eq_stock_holder_number_avg_a_share_holders]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_holder_number_avg_a_share_holders
- [[matrix/ricequant_cn_eq_stock_holder_number_avg_share_holders|ricequant_cn_eq_stock_holder_number_avg_share_holders]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_holder_number_avg_share_holders
- [[matrix/ricequant_cn_eq_stock_holder_number_a_share_holders|ricequant_cn_eq_stock_holder_number_a_share_holders]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_holder_number_a_share_holders
- [[matrix/ricequant_cn_eq_stock_holder_number_avg_circulation_share_holders|ricequant_cn_eq_stock_holder_number_avg_circulation_share_holders]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_holder_number_avg_circulation_share_holders
