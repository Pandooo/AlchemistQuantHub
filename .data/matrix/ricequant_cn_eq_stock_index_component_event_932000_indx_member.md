# ricequant_cn_eq_stock_index_component_event_932000_indx_member

> 上游: [[raw/ricequant/cn_indx_component/README|cn_indx_component]]

## 1. 来源信息
- matrix 来源: ricequant.index_components — 中证2000指数 932000.INDX
- 数据变形描述: event_state_snapshot: per-index complete component snapshots -> event-date stock membership state
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v1 (更新原因: RiceQuant index_components 事件型 raw 构建主要指数成分变动 matrix)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_indx_component/README|cn_indx_component]]
- raw 字段: index_id, secu_code, date, event_type, create_tm
- 提取片段: data/pipeline/sources/ricequant/cn_indx_component/build_component_matrices.py

## 3. 使用限制 + 数据局限
- 适用范围: A股 中证2000指数 (932000.INDX) 历史成分；列为 RiceQuant A 股股票全集
- 时间范围: 2023-08-31 - 2026-06-04
- 复权方式: 不复权
- 频率: event_state_snapshot
- 已知局限: 每个事件日来自 RiceQuant index_components 的完整成分集合; 若指数最后成分变化早于 raw 水位日, matrix 在 raw 水位日重复最新完整快照以避免 stale 误报; matrix 值 1 表示成员；NaN 表示该事件日显式非成员; index 为成分事件日期, 不是日频交易日; 消费端应使用 MatrixAdapter.load_state_panel 或 state_at 做 row-level as-of 展开

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/ricequant_cn_eq_stock_index_component_event_000905_xshg_member|ricequant_cn_eq_stock_index_component_event_000905_xshg_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_index_component_event_000905_xshg_member
- [[matrix/ricequant_cn_eq_stock_index_component_event_000300_xshg_member|ricequant_cn_eq_stock_index_component_event_000300_xshg_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_index_component_event_000300_xshg_member
- [[matrix/ricequant_cn_eq_stock_index_component_event_000906_xshg_member|ricequant_cn_eq_stock_index_component_event_000906_xshg_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_index_component_event_000906_xshg_member
- [[matrix/ricequant_cn_eq_stock_index_component_event_000510_xshg_member|ricequant_cn_eq_stock_index_component_event_000510_xshg_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_index_component_event_000510_xshg_member
- [[matrix/ricequant_cn_eq_stock_index_component_event_000016_xshg_member|ricequant_cn_eq_stock_index_component_event_000016_xshg_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_index_component_event_000016_xshg_member
- [[matrix/ricequant_cn_eq_stock_index_component_event_399006_xshe_member|ricequant_cn_eq_stock_index_component_event_399006_xshe_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_index_component_event_399006_xshe_member
- [[matrix/ricequant_cn_eq_stock_index_component_event_000001_xshg_member|ricequant_cn_eq_stock_index_component_event_000001_xshg_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_index_component_event_000001_xshg_member
- [[matrix/ricequant_cn_eq_stock_index_component_event_000852_xshg_member|ricequant_cn_eq_stock_index_component_event_000852_xshg_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_index_component_event_000852_xshg_member
- [[matrix/ricequant_cn_eq_stock_index_component_event_000985_xshg_member|ricequant_cn_eq_stock_index_component_event_000985_xshg_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_index_component_event_000985_xshg_member
- [[matrix/ricequant_cn_eq_stock_index_component_event_399001_xshe_member|ricequant_cn_eq_stock_index_component_event_399001_xshe_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_index_component_event_399001_xshe_member
