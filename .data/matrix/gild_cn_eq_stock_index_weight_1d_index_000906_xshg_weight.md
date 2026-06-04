# gild_cn_eq_stock_index_weight_1d_index_000906_xshg_weight

> 上游: [[raw/gild/cn_eq_index_weight/README|cn_eq_index_weight]]

## 1. 来源信息
- matrix 来源: gild.cn_eq_index_weight - LC_IndexComponentsWeight, indexcode=000906
- 数据变形描述: OTV event snapshot: filter CSI 800 indexcode=000906; expand each observed enddate to full ever-seen component universe with explicit 0 for non-components
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v3 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/gild/cn_eq_index_weight/README|cn_eq_index_weight]]
- raw 字段: indexcode, stockcode, enddate, weight
- 提取片段: filter indexcode == '000906'; dedup(enddate, stockcode); complete observed snapshot dates x ever-seen stocks; fill missing weight=0

## 3. 使用限制 + 数据局限
- 适用范围: CSI 800 index weight full local history for indexcode=000906
- 时间范围: 2005-01-31 - 2026-05-29
- 复权方式: not applicable
- 频率: event_state_snapshot
- 已知局限: Rows are weight publication/effective snapshot dates, not daily trading calendar dates.; Every snapshot date is complete over the ever-seen component universe; non-components are explicit 0 weight.; Weight unit follows Gild source: percent.

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)
