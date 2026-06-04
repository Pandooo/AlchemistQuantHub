# ricequant_cn_eq_stock_universe_1d_index_932000_indx_member

> 上游: [[raw/ricequant/cn_indx_component/README|cn_indx_component]] · 下游: [[matrix/catalog|Matrix catalog]]

## 1. 来源信息
- matrix 来源: ricequant.cn_indx_component — 中证2000指数 932000.INDX
- 数据变形描述: per-index OTV membership: component snapshots → diff events (enter=1, exit=0) → trading-calendar as-of → date × symbol 0/1
- 初始化时间: 2026-06-01
- 更新时间: 2026-06-01
- 初始化用户: codex
- 当前版本: v3 (更新原因: 指数池成分事实源切换到 RiceQuant index_components)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_indx_component/README|cn_indx_component]]
- raw 字段: index_id, secu_code, date
- 提取片段: quant_core/data/universe_membership.py

## 3. 使用限制 + 数据局限
- 适用范围: A股 中证2000指数 (932000.INDX) 历史成分
- 时间范围: 2000-01-04 - 2026-05-28
- 复权方式: 不复权
- 频率: 1d
- 已知局限: 每个 RiceQuant index_components 采样日按完整成分截面解释; 若 raw 采样不是日频, 调仓日内变更以最近一次可见快照为准; 日历锚使用 ricequant_cn_eq_stock_quote_1d_close; 每个 RiceQuant 指数代码单独落 matrix, 不生成 index × symbol OOTV 超宽表

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/ricequant_cn_eq_stock_universe_1d_index_000852_xshg_member|ricequant_cn_eq_stock_universe_1d_index_000852_xshg_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_universe_1d_index_000852_xshg_member
- [[matrix/ricequant_cn_eq_stock_universe_1d_index_000001_xshg_member|ricequant_cn_eq_stock_universe_1d_index_000001_xshg_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_universe_1d_index_000001_xshg_member
- [[matrix/ricequant_cn_eq_stock_universe_1d_index_000985_xshg_member|ricequant_cn_eq_stock_universe_1d_index_000985_xshg_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_universe_1d_index_000985_xshg_member
- [[matrix/ricequant_cn_eq_stock_universe_1d_index_000002_xshg_member|ricequant_cn_eq_stock_universe_1d_index_000002_xshg_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_universe_1d_index_000002_xshg_member
- [[matrix/ricequant_cn_eq_stock_universe_1d_index_000016_xshg_member|ricequant_cn_eq_stock_universe_1d_index_000016_xshg_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_universe_1d_index_000016_xshg_member
- [[matrix/ricequant_cn_eq_stock_universe_1d_all_market_member|ricequant_cn_eq_stock_universe_1d_all_market_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_universe_1d_all_market_member
- [[matrix/ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member|ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member
- [[matrix/ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member|ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member
- [[matrix/ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member|ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member
- [[matrix/ricequant_cn_eq_stock_universe_1d_index_000510_xshg_member|ricequant_cn_eq_stock_universe_1d_index_000510_xshg_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_universe_1d_index_000510_xshg_member
