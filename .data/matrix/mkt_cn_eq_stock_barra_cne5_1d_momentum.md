# mkt_cn_eq_stock_barra_cne5_1d_momentum

> 上游: [[raw/mkt/cn_eq_barra_cne5/README|cn_eq_barra_cne5]]

## 1. 来源信息
- matrix 来源: MKT.T_BARRA_CNE5S_LOCALID_RSK official Barra CNE5 rsk - momentum
- 数据变形描述: OTV pivot trade_date by trade_code for official CNE5 style exposure momentum; duplicate date-symbol rows keep last
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v3 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/mkt/cn_eq_barra_cne5/rsk/README|rsk]]
- raw 字段: trade_date, trade_code, momentum
- 提取片段: read rsk/*.parquet; keep valid A-share trade_code; pivot(index=(trade_date,trade_date), columns=trade_code, values=momentum)

## 3. 使用限制 + 数据局限
- 适用范围: A-share all market
- 时间范围: 2000-01-04 - 2026-06-03
- 复权方式: not applicable
- 频率: 1d
- 已知局限: CNE5 rsk exposure only; dret factor returns are unavailable after 2001 in this raw source.

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/mkt_cn_eq_stock_barra_cne5_1d_resvol|mkt_cn_eq_stock_barra_cne5_1d_resvol]]: 同 (源/大类/子类/类型) 不同 indicator: mkt_cn_eq_stock_barra_cne5_1d_resvol
- [[matrix/mkt_cn_eq_stock_barra_cne5_1d_btop|mkt_cn_eq_stock_barra_cne5_1d_btop]]: 同 (源/大类/子类/类型) 不同 indicator: mkt_cn_eq_stock_barra_cne5_1d_btop
- [[matrix/mkt_cn_eq_stock_barra_cne5_1d_leverage|mkt_cn_eq_stock_barra_cne5_1d_leverage]]: 同 (源/大类/子类/类型) 不同 indicator: mkt_cn_eq_stock_barra_cne5_1d_leverage
- [[matrix/mkt_cn_eq_stock_barra_cne5_1d_growth|mkt_cn_eq_stock_barra_cne5_1d_growth]]: 同 (源/大类/子类/类型) 不同 indicator: mkt_cn_eq_stock_barra_cne5_1d_growth
- [[matrix/mkt_cn_eq_stock_barra_cne5_1d_earnyild|mkt_cn_eq_stock_barra_cne5_1d_earnyild]]: 同 (源/大类/子类/类型) 不同 indicator: mkt_cn_eq_stock_barra_cne5_1d_earnyild
- [[matrix/mkt_cn_eq_stock_barra_cne5_1d_sizenl|mkt_cn_eq_stock_barra_cne5_1d_sizenl]]: 同 (源/大类/子类/类型) 不同 indicator: mkt_cn_eq_stock_barra_cne5_1d_sizenl
- [[matrix/mkt_cn_eq_stock_barra_cne5_1d_beta|mkt_cn_eq_stock_barra_cne5_1d_beta]]: 同 (源/大类/子类/类型) 不同 indicator: mkt_cn_eq_stock_barra_cne5_1d_beta
- [[matrix/mkt_cn_eq_stock_barra_cne5_1d_size|mkt_cn_eq_stock_barra_cne5_1d_size]]: 同 (源/大类/子类/类型) 不同 indicator: mkt_cn_eq_stock_barra_cne5_1d_size
- [[matrix/mkt_cn_eq_stock_barra_cne5_1d_liquidty|mkt_cn_eq_stock_barra_cne5_1d_liquidty]]: 同 (源/大类/子类/类型) 不同 indicator: mkt_cn_eq_stock_barra_cne5_1d_liquidty
