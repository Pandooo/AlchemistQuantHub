---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: reportdate
  symbol_col: fund_code
  form: OOTV
  field_roles:
    ann_date: infopubldate
    biz_date: reportdate
    symbol: fund_code
    object1: fund_code
    object2: contract_code
    indicator: direction
    value: market_value
    snapshot_date: reportdate
  object1_col: fund_code
  object2_col: contract_code
  indicator_col: direction
  snapshot_date_col: reportdate
  value_col: market_value
  state_semantics: disclosed_derivative_position_snapshot
  missing_semantics: absence_unknown_not_zero
---

# cn_fund_future_portfolio_detail — 公募基金期货投资明细

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

基金定期报告披露的期货持仓明细: 逐合约持仓量/市值/公允价值变动, 含多空方向, 按年分区.

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | MF_FundFuturesDetail (table_id=1939) |
| 导出脚本 | gild_export.py (key=fund_futures_detail) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股公募基金 (SecuCategory=8) 持有的场内期货合约 |
| 时间 | reportdate 2012-06 ~ 至今 |
| 频率 | 季度 (季报/中报/年报披露后入库) |

## 3. 数据组织形式

**OTV (Object x Time x Value)** — 基金 x 报告期 x 逐合约持仓. direction 区分多(1)/空(2), 空头市值和持仓量为负值.

## 4. 主键与唯一性

业务主键: `(fund_code, reportdate, serialnumber)` — 实测零重复. 等价键: `(fund_code, reportdate, contract_code, direction)`.

## 5. 注意事项

1. 空头 market_value / contracts_held 为负值, 计算总敞口需 abs()
2. contract_type=77 (商品期货) 实际存在但官方备注未列出, 需显式过滤
3. 非季末 reportdate 约 0.5% (新基金首份报告), 截面分析建议过滤
4. 2012 年前无数据 (股指期货 2010 上市, 聚源录入起点 2012-06-30)
5. infopubldate 为 PIT 锚, 因子构建必须用此字段做时间切分

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | ~18,824 |
| 列数 | 13 |
| 2025 年行数 | 3,537 |
| 2026 年行数 | 969 |

## 7. 备注 (官方 [注X] 全量留档)

- **[注1] InnerCode (基金内部编码)**: 与 `SecuMain` 中的 `InnerCode` 关联, 得到基金的交易代码 / 简称等。当基金交易代码非主代码时, 与 `MF_CodeRelationshipNew` 中的 `RelatedInnerCode` 关联 (CodeDefine=21) 取主代码 InnerCode。
- **[注2] ContractInnerCode (期货合约内部编码)**: 与 `Fut_ContractMain` 中 `ContractInnerCode` 关联, 得到期货合约的基本信息。
- **[注3] ContractType (期货合约类型)**: 与 `CT_SystemConst` 表的 DM 字段关联 (LB=1177 AND DM IN (22,76)), 取期货合约类型的具体描述: **22=股指期货, 76=国债期货**。
- **[注4] SharesNature (持仓性质)**: 固定常量 — **1=多, 2=空**。
