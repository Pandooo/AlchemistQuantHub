# gild_cn_eq_stock_industry_sw1_firstindustrycode

> 上游: [[raw/gild/cn_eq_stock_industry/README|cn_eq_stock_industry]]

## 1. 来源信息
- matrix 来源: gild LC_ExgIndustry + LC_ExgIndChange PIT stitched SW1/SW2021
- matrix 类型: raw_direct
- 数据变形描述: event_state_snapshot: raw intervals -> event-date complete symbol industry state
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v3 (更新原因: 修复稀疏事件 matrix 覆盖断点)

## 2. raw 使用描述
- 来源 raw: [[raw/gild/cn_eq_stock_industry/README|cn_eq_stock_industry]]
- raw 字段: secucode, infopubldate, canceldate, standard, standard_name, firstindustrycode
- 提取片段: classification/change standard in ('9', '24', '38', '41'); intervals [infopubldate,canceldate) -> event-date full state snapshots

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 1984-05-09 - 2026-06-08
- 复权方式: 不复权
- 频率: event_state_snapshot
- 已知局限: PIT 拼接申万行业: standard=41 新版发布前沿用 9/24/38, 发布后由 41 接管; index 为行业事件发生日期, 不是日频交易日; NaN 表示该事件日无 active 行业状态, 消费端不得列级 ffill 覆盖

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- [[matrix/ricequant_cn_eq_stock_industry_sw1_firstindustrycode|ricequant_cn_eq_stock_industry_sw1_firstindustrycode]]: 不同源 (同 region/category/indicator): ricequant_cn_eq_stock_industry_sw1_firstindustrycode

### 4.2 同源其他可替代
- [[matrix/gild_cn_eq_stock_industry_zx1_firstindustrycode|gild_cn_eq_stock_industry_zx1_firstindustrycode]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_industry_zx1_firstindustrycode
