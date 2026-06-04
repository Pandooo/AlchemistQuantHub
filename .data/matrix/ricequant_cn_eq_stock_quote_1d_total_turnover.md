# ricequant_cn_eq_stock_quote_1d_total_turnover

> 上游: [[raw/ricequant/cn_cs_quote_1d/README|cn_cs_quote_1d]]

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_quote_1d — total_turnover
- 数据变形描述: OTV dual index (ann==biz) — full rebuild after raw backfill to 2000
- 初始化时间: 2026-05-25
- 更新时间: 2026-06-02
- 初始化用户: panyue
- 当前版本: v4 (更新原因: data-pipeline-update incremental overlap 10d)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_quote_1d/README|cn_cs_quote_1d]]
- raw 字段: secu_code, date, total_turnover
- 提取片段: raw[['date','secu_code','total_turnover']] → pivot(ann=biz=date, sym=secu_code, val=total_turnover)

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 2000-01-04 - 2026-06-01
- 复权方式: 不复权
- 频率: 1d
- 已知局限: 未复权 (与 cn_cs_adj_factor 配合用); 米筐 OHLCV 早于 2000-01-04 不可获取, 实际起点 2000-01-04

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- .data/matrix/ricequant_cn_eq_stock_quote_1d_prev_close.parquet: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_prev_close
- .data/matrix/ricequant_cn_eq_stock_quote_1d_high_adj.parquet: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_high_adj
- .data/matrix/ricequant_cn_eq_stock_quote_1d_open_adj.parquet: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_open_adj
- .data/matrix/ricequant_cn_eq_stock_quote_1d_high.parquet: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_high
- .data/matrix/ricequant_cn_eq_stock_quote_1d_open.parquet: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_open
- .data/matrix/ricequant_cn_eq_stock_quote_1d_close.parquet: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_close
- .data/matrix/ricequant_cn_eq_stock_quote_1d_adj_factor.parquet: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_adj_factor
- .data/matrix/ricequant_cn_eq_stock_quote_1d_low_adj.parquet: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_low_adj
- .data/matrix/ricequant_cn_eq_stock_quote_1d_volume.parquet: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_volume
- .data/matrix/ricequant_cn_eq_stock_quote_1d_close_adj.parquet: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_close_adj
- .data/matrix/ricequant_cn_eq_stock_quote_1d_low.parquet: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_low
- .data/matrix/ricequant_cn_eq_stock_quote_1d_suspended.parquet: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_quote_1d_suspended
