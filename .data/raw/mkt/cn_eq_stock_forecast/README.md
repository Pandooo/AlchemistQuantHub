---
matrix_schema:
  ann_date_col: trade_date
  biz_date_col: trade_date
  symbol_col: trade_code
  form: OTV
  field_roles:
    ann_date: trade_date
    biz_date: trade_date
    symbol: trade_code
---

# cn_eq_stock_forecast

> 导航: [[raw/mkt/README|← MKT]] · [[raw/mkt/FIELD_INDEX|字段索引]]

MKT 内部库中的朝阳永续 A 股 TTM 滚动一致预期子集，来源表为 `MKT.CN_EQ_STOCK_FORECAST`。

## 数据结构

- 缓存: `.data/raw/mkt/cn_eq_stock_forecast/{year}.parquet`
- 分区: 年度分区
- 主键: `(trade_code, trade_date)`
- 当前覆盖: 2026 年增量
- 导入方式: `agent/skills/data/mkt/scripts/mkt_import.py` 检测增量包后自动按年度合并

## 字段说明

完整字段索引见 [[raw/mkt/FIELD_INDEX|FIELD_INDEX]] 的 `cn_eq_stock_forecast` 章节。

| 字段 | 类型 | 说明 |
|------|------|------|
| trade_code | string | A 股代码，如 `000001.SZ` |
| sec_name | string | 证券简称 |
| trade_date | datetime | 一致预期统计日期 |
| con_or_roll | float64 | TTM 滚动一致预期营业收入 |
| con_np_roll | float64 | TTM 滚动一致预期净利润 |
| con_eps_roll | float64 | TTM 滚动一致预期 EPS |
| con_na_roll | float64 | TTM 滚动一致预期净资产 |
| con_pb_roll | float64 | TTM 滚动一致预期 PB |
| con_ps_roll | float64 | TTM 滚动一致预期 PS |
| con_pe_roll | float64 | TTM 滚动一致预期 PE |
| con_peg_roll | float64 | TTM 滚动一致预期 PEG |
| con_roe_roll | float64 | TTM 滚动一致预期 ROE |
| con_npcgrate_2y_roll | float64 | TTM 滚动一致预期两年净利润复合增速 |
| con_or_yoy_roll | float64 | TTM 滚动一致预期营业收入同比 |
| con_np_yoy_roll | float64 | TTM 滚动一致预期净利润同比 |

## 使用注意

- 这是 GoGoal 独立库的精简落地子集；完整朝阳永续数据优先查看 [[raw/gogoal/README|GoGoal raw]]。
- 该表当前只有 2026 年增量文件；历史全量覆盖需要后续远端补导。
