# wind_cn_eq_stock_industry_wind_l1_index_code_id

> 上游: [[raw/wind/cn_eq_index_wind_members/README|cn_eq_index_wind_members]]

## 1. 来源信息
- matrix 来源: wind.cn_eq_index_wind_members + cn_eq_index_basicinfo — Wind L1 membership
- 数据变形描述: event_state_snapshot: Wind L1 index membership intervals -> event-date complete stock industry code-id state
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v1 (更新原因: legacy_single_factors_daily Wind industry return input)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_index_wind_members/README|cn_eq_index_wind_members]]
- raw 字段: wind_code, s_con_windcode, s_con_indate, s_con_outdate, cur_sign, cn_eq_index_basicinfo.s_info_indexcode
- 提取片段: filter cn_eq_index_basicinfo publisher=万得信息技术股份有限公司, s_info_indexstyle=Wind行业指数, s_info_indexcode=647002001; members intervals [s_con_indate,s_con_outdate) -> state snapshots

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 1990-12-19 - 2026-06-08
- 复权方式: 不复权
- 频率: event_state_snapshot
- 已知局限: 该 matrix 是 Wind 一级行业 882xxx.WI 体系, 不是 801xxx.SI 申万一级体系; matrix 值为 stable code id; id 到 Wind 指数代码映射见脚本 build_legacy_single_factor_matrices.py 的 dry-run 输出; index 为成员变更事件日, 不是日频交易日

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)
