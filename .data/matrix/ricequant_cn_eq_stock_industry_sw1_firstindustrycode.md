# ricequant_cn_eq_stock_industry_sw1_firstindustrycode

> 上游: [[raw/ricequant/cn_indx_component/README|cn_indx_component]]

## 1. 来源信息
- matrix 来源: ricequant.index_components — 申万一级行业指数 801xxx.INDX
- matrix 类型: source_normalized
- 数据变形描述: event_state_snapshot: SW1 industry-index component snapshots -> event-date stock firstindustrycode state
- 派生公式: source_normalized: filter RiceQuant cn_indx_component to SW1 first-level industry indices; maintain each industry index complete component state; combine active SW1 indices by event date into stock -> 801xxx industry code.
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v1 (更新原因: 使用 RiceQuant index_components 替换 Gild 申万一级行业成分)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_indx_component/README|cn_indx_component]]
- raw 字段: index_id, secu_code, date, event_type, create_tm
- 提取片段: data/pipeline/sources/ricequant/cn_indx_component/build_component_matrices.py

## 3. 使用限制 + 数据局限
- 适用范围: A股全市场申万一级行业归属；列为 RiceQuant A 股股票全集
- 时间范围: 2005-01-31 - 2026-06-05
- 复权方式: not applicable
- 频率: event_state_snapshot
- 已知局限: ann_date=biz_date=RiceQuant index_components 快照日期；供应商未提供独立公告日。; 只使用 801010-801230、801710-801790、801880、801890、801950-801980 等申万一级行业指数。; 同一股票若在同一事件日落入多个 active 一级行业，按较新发布行业指数代码覆盖；summary 记录 duplicate_assignments。; matrix 值为申万一级行业指数数字代码，如 801010.0；NaN 表示该事件日无 active 行业状态。; 消费端应使用 MatrixAdapter.load_state_panel/state_at 做 row-level as-of 展开。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- [[matrix/gild_cn_eq_stock_industry_sw1_firstindustrycode|gild_cn_eq_stock_industry_sw1_firstindustrycode]]: 不同源 (同 region/category/indicator): gild_cn_eq_stock_industry_sw1_firstindustrycode

### 4.2 同源其他可替代
- (待 agent 补充)
