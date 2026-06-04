# ricequant_cn_eq_stock_universe_1d_all_market_member

> 上游: [[raw/ricequant/cn_cs_instrument/README|cn_cs_instrument]] · 下游: [[matrix/catalog|Matrix catalog]]

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_instrument — listed_date/de_listed_date
- 数据变形描述: all-market OTV membership: listed_date=1, de_listed_date=0 → trading-calendar as-of → date × symbol 0/1
- 初始化时间: 2026-06-02
- 更新时间: 2026-06-02
- 初始化用户: codex
- 当前版本: v3 (更新原因: 区间 membership 改为 as-of 构建并切换到 ricequant 日历锚)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_instrument/README|cn_cs_instrument]]
- raw 字段: secu_code, listed_date, de_listed_date, status
- 提取片段: quant_core/data/universe_membership.py

## 3. 使用限制 + 数据局限
- 适用范围: A股全市场
- 时间范围: 2000-01-04 - 2026-06-01
- 复权方式: 不复权
- 频率: 1d
- 已知局限: 米筐 cn_cs_instrument 不含北交所; 日历锚使用 ricequant_cn_eq_stock_quote_1d_close; de_listed_date=0000-00-00 按仍在市处理

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/ricequant_cn_eq_stock_universe_1d_index_000852_xshg_member|ricequant_cn_eq_stock_universe_1d_index_000852_xshg_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_universe_1d_index_000852_xshg_member
- [[matrix/ricequant_cn_eq_stock_universe_1d_index_000001_xshg_member|ricequant_cn_eq_stock_universe_1d_index_000001_xshg_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_universe_1d_index_000001_xshg_member
- [[matrix/ricequant_cn_eq_stock_universe_1d_index_000985_xshg_member|ricequant_cn_eq_stock_universe_1d_index_000985_xshg_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_universe_1d_index_000985_xshg_member
- [[matrix/ricequant_cn_eq_stock_universe_1d_index_000002_xshg_member|ricequant_cn_eq_stock_universe_1d_index_000002_xshg_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_universe_1d_index_000002_xshg_member
- [[matrix/ricequant_cn_eq_stock_universe_1d_index_000016_xshg_member|ricequant_cn_eq_stock_universe_1d_index_000016_xshg_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_universe_1d_index_000016_xshg_member
- [[matrix/ricequant_cn_eq_stock_universe_1d_index_932000_indx_member|ricequant_cn_eq_stock_universe_1d_index_932000_indx_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_universe_1d_index_932000_indx_member
- [[matrix/ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member|ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member
- [[matrix/ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member|ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member
- [[matrix/ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member|ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member
- [[matrix/ricequant_cn_eq_stock_universe_1d_index_000510_xshg_member|ricequant_cn_eq_stock_universe_1d_index_000510_xshg_member]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_universe_1d_index_000510_xshg_member
