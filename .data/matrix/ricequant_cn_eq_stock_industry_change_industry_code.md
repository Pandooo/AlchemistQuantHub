# ricequant_cn_eq_stock_industry_change_industry_code

> 上游: [[raw/ricequant/cn_cs_industry_change/README|cn_cs_industry_change]]

## 1. 来源信息
- matrix 来源: ricequant.get_industry_change()
- 数据变形描述: event_state_snapshot: RiceQuant industry intervals -> event-date complete industry-code state
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v1 (更新原因: COMPOSITE_CSP r3 research source switch to RiceQuant)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_industry_change/README|cn_cs_industry_change]]
- raw 字段: secu_code, start_date, cancel_date, industry, industry_code
- 提取片段: drop exact duplicates; map industry name through INDUSTRY_CODE_MAP; intervals [start_date,cancel_date) -> event-date full state snapshots

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 1990-12-01 - 2026-06-03
- 复权方式: 不复权
- 频率: event_state_snapshot
- 已知局限: RiceQuant raw 未声明申万/中信标准, 行业名称与申万一级基本吻合但不保证完全一致; matrix 值为 build_industry_matrix.py 内 INDUSTRY_CODE_MAP 的稳定数值 code; index 为行业事件发生日期, 不是日频交易日; NaN 表示该事件日无 active 行业状态, 消费端不得列级 ffill 覆盖; cancel_date>=2100-01-01 视为 open-ended, 不生成 2200 年退出事件

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)
