---
matrix_schema:
  ann_date_col: date
  biz_date_col: date
  symbol_col: secu_code
  form: OTV
  visibility_semantics: date_is_vendor_visible_record_date_info_date_duplicate_candidate
  field_roles:
    ann_date: date
    biz_date: date
    symbol: secu_code
---

# cn_cs_consensus_prob — A股一致预期超预期概率

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 时间语义

- `ann_date`: `date`。这是米筐返回的记录日期 / 本地 PIT 可见日。
- `biz_date`: `date`。该 raw 是事件识别记录流, 默认以记录日作为业务归属日；如按预测报告期或研报发布日期建 matrix, 必须另建专用 contract。
- `info_date` 当前与 `date` 高度一致, 但不作为默认 `ann_date`; 后续构建前需按具体消费口径确认。

## 数据说明

- **提供商**: 米筐 RQData
- **API**: `rqdatac.consensus.get_expect_prob(expect_prob="exceed")`
- **用途**: 记录分析师报告摘要中被米筐识别为超预期的信息、对应预测利润及一致预期对照，可用于分析师预期差、业绩超预期信号、报告事件驱动等研究。
- **接入方式**: `auto-data:ricequant` → `data/pipeline/sources/ricequant/cli.py` 按年落盘
- **下游**: 如需进入因子/策略消费，先通过 matrix-build 转为 `.data/matrix` 后使用。

## 数据概况

- **覆盖范围**: 2011~2026
- **总行数**: 202,497
- **总大小**: 约 16.32 MB
- **分区**: 按年 `{year}.parquet`，共 16 个文件
- **校验**: `ricequant verify cn_cs_consensus_prob` 通过

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码，项目标准格式 |
| date | datetime64[ns] | 米筐记录日期 / 可见日 |
| report_year | int64 | 预测报告年份 |
| report_period | object | 预测报告期，如 q4 |
| info_classification | int64 | 信息分类代码 |
| institute | object | 发布机构 |
| info_summary | object | 米筐识别的信息摘要 |
| report_date | datetime64[ns] | 研报发布日期 |
| title | object | 研报标题 |
| author | object | 研报作者 |
| est_profit | object | 本期预测利润 |
| report_date_last | datetime64[ns] | 上次研报发布日期 |
| title_last | object | 上次研报标题 |
| est_profit_last | object | 上次预测利润 |
| info_date | datetime64[ns] | 信息日期 |
| report_type | object | 报告类型 |
| forecast_profit_max | object | 业绩预告利润上限 |
| forecast_profit_min | object | 业绩预告利润下限 |
| profit | object | 利润 |
| profit_q | object | 单季度利润 |
| forecast_profit_growth_limit | object | 业绩预告增速区间 |
| profit_growth | object | 利润增速 |
| forcast_profit_growth_limit_q | object | 单季度业绩预告增速区间，保留米筐原字段拼写 |
| profit_growth_q | object | 单季度利润增速 |
| fin_report_date_last | datetime64[ns] | 最近一次财报日期 |
| fin_report_type_last | float64 | 最近一次财报类型 |
| forecast_profit_max_last | object | 上次业绩预告利润上限 |
| forecast_profit_min_last | object | 上次业绩预告利润下限 |
| profit_last | object | 上次利润 |
| con_calc_date | datetime64[ns] | 一致预期计算日期 |
| con_profit | object | 当前一致预期利润 |
| con_calc_date_last | datetime64[ns] | 上次一致预期计算日期 |
| con_profit_last | object | 上次一致预期利润 |
| con_profit_q_last | object | 上次单季度一致预期利润 |
| con_profit_gr_last | object | 上次一致预期利润增速 |
| con_profit_gr_q_last | object | 上次单季度一致预期利润增速 |
| expect_rate | object | 预期差比例 |
| rice_create_tm | datetime64[ns] | 米筐数据入库时间 |
| create_tm | datetime64[ns] | 数据源原始创建时间 |

## 主键

建议使用 `(secu_code, date, institute, title)` 作为业务去重键；同日同股可能存在多机构、多报告记录。

## 已知限制

- 多个数值字段按米筐原始返回以 object 存储，使用前需按业务口径转换为数值。
- `date` 是本地 PIT 可见日，严格事件研究时仍应核对 `report_date` 与 `create_tm`。
- 本 raw 尚未自动转 matrix；消费前必须通过 matrix-build 落成 PIT matrix。
