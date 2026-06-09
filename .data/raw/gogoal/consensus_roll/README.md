---
matrix_schema:
  ann_date_col: con_date
  biz_date_col: con_date
  symbol_col: stock_code
  form: OTV
  field_roles:
    ann_date: con_date
    biz_date: con_date
    symbol: stock_code
---

# consensus_roll (个股一致预期滚动数据表)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]
> 下游计划: [[matrix/gogoal_cn_eq_stock_consensus_roll_1d_con_np_roll|con_np_roll matrix]]

源表: `con_forecast_roll_stk` | 类型: by_year | 主键: `(stock_code, con_date)`

缓存路径: `.data/raw/gogoal/consensus_roll/`

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| stock_code | 股票代码 | varchar | 6 位 A 股代码 |
| stock_name | 股票简称 | varchar |  |
| con_date | 一致预期日期 | date | 统计日期, 同时作为 ann_date / biz_date |
| con_or_roll | TTM 滚动一致预期营业收入 | float | 单位: 万元 |
| con_np_roll | TTM 滚动一致预期净利润 | float | 单位: 万元; `RECON_CON_EP` 原文 p35 对应字段 |
| con_eps_roll | TTM 滚动一致预期 EPS | float | 单位: 元 |
| con_na_roll | TTM 滚动一致预期净资产 | float | 单位: 万元 |
| con_pb_roll | TTM 滚动一致预期 PB | float |  |
| con_ps_roll | TTM 滚动一致预期 PS | float |  |
| con_pe_roll | TTM 滚动一致预期 PE | float |  |
| con_peg_roll | TTM 滚动一致预期 PEG | float |  |
| con_roe_roll | TTM 滚动一致预期 ROE | float | % |
| con_npcgrate_2y_roll | TTM 滚动一致预期两年净利润复合增速 | float | % |
| con_or_yoy_roll | TTM 滚动一致预期营业收入同比 | float | % |
| con_np_yoy_roll | TTM 滚动一致预期净利润同比 | float | % |

## 算法说明

该表为朝阳永续原生滚动一致预期表, 与 `consensus` 的按预测年度 `con_np` 不同。根据 2026 样本抽查, `con_np_roll` 与当年/下一年一致预期净利润按自然日进度滚动后的结果一致, 但应优先消费本表原生字段, 不应在因子侧用 FY0/FY1 手工重建替代。

## 已知限制

- 当前本地已导入 `2006.parquet` ~ `2026.parquet` 全量分区, 覆盖 `2006-01-04 ~ 2026-06-01`; `con_np_roll` 非空覆盖约 99.8%。
- 本表不含 `con_np_type` / `con_np_hisdate`; 预测类型过滤应在原始 `consensus` 表或供应商口径说明中另行审计。

## 数据替代方向

- 同源年度一致预期表: [[raw/gogoal/consensus/README|consensus]]
- 内部 MKT 子集: [[raw/mkt/cn_eq_stock_forecast/README|cn_eq_stock_forecast]]
