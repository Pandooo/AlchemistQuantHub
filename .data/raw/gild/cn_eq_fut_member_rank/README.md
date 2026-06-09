---
matrix_schema:
  ann_date_col: trade_date
  biz_date_col: trade_date
  symbol_col: contract_code
  form: OOTV
  object1_col: contract_code
  object2_col: member_code
  indicator_col: indicator_code
  snapshot_date_col: trade_date
  value_col: volume
  state_semantics: topn_rank_snapshot
  missing_semantics: outside_topn_unknown
  field_roles:
    ann_date: trade_date
    biz_date: trade_date
    symbol: contract_code
    object1: contract_code
    object2: member_code
    indicator: indicator_code
    value: volume
    snapshot_date: trade_date
---

# cn_eq_fut_member_rank — CFFEX 期货会员持仓排名

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

中金所期货会员按交易合约的持买仓量/持卖仓量 Top20 排名, 含股指期货 + 国债期货。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | Fut_MemberRankByContract (table_id=959) |
| 导出脚本 | gild_export.py (key=eq_fut_member_rank) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | CFFEX (IF/IH/IC/IM 股指 + TF/T/TS/TL 国债) |
| 时间 | 2010 ~ 至今 |
| 频率 | 日频 (前 20 名席位 x 持买/持卖两方向) |

## 3. 数据组织形式

OOTV (合约 x 会员方向 x 交易日 x 持仓量) — indicator_code=3 持买仓量, =4 持卖仓量, 每方向每日 <= 20 行。

## 4. 主键与唯一性

业务主键: `(trade_date, contract_code, indicator_code, rank)`

## 5. 注意事项

1. 仅 CFFEX — 不含 SHFE/DCE/ZCE/GFEX 商品期货
2. 仅持买/持卖 (indicator_code 3/4) — 成交量排名 (1) 未导出
3. 仅前 20 名 — 全市场总持仓不能用本表 sum 推算
4. volume_change 为同合约同方向同席位日环比, 主力换月时不跨合约累计
5. member_name 跨年可能有简称变更, 严格以 member_code 为准

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 数十万/年 (8 品种 x 2 方向 x 20 席位 x 242 交易日) |
| 列数 | 12 |

## 字段定义

下表 "列名(官方)" 列出 `Fut_MemberRankByContract` 原表全部 18 列 (含 2 个 group header 占位); "列名(本地)" 为 `gild_export.py` 落地到 parquet 的列. **本地导出 11 列**, 6 列未落地 (ID/ContractInnerCode/ReportPeriod/MemberInnerCode/UpdateTime/JSID), 2 个 group header 不是真实数据列.

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | N | ID | 聚源行主键 | ✗ |
| EndDate | trade_date | date | N | 截止日期 | 交易日 | ✓ |
| ExchangeCode | exchange_code | number(10) | N | 交易所 | [注1] 取值 10/11/13/15/17/20, 本地导出固定 20 (CFFEX) | ✓ |
| (group: 会员信息) | — | — | — | 会员信息 | 官方字典分组占位, 非数据列 | ✗ |
| ContractInnerCode | — | number(10) | N | 合约内部编码 | [注2] 期货合约 → Fut_ContractMain; 期货品种 → Fut_FuturesContract | ✗ |
| ContractCode | contract_code | varchar2(10) | Y | 合约代码 | 实盘合约代码 (如 IF2410 / T2412) | ✓ |
| ReportPeriod | — | number(10) | N | 数据统计期间 | [注3] LB=1074, 本地仅取 5=日 | ✗ |
| RankNumber | rank | number(10) | Y | 名次 | 本地仅取 ≤ 20 | ✓ |
| MemberInnerCode | — | number(10) | Y | 机构内部编码 | [注4] 期货合约 → LC_InstiArchive.CompanyCode AND IfExisted=1; 上海期货交易所品种合约 → 6=期货公司, 9=非期货公司 | ✗ |
| MemberCode | member_code | varchar2(20) | Y | 会员号 | [注5] 按交易所披露入库; 上海期货交易所期货公司/非期货公司聚源自定义为 JY6 / JY9 | ✓ |
| MemberAbbr | member_name | varchar2(200) | Y | 会员简称 | 期货公司中文简称 | ✓ |
| (group: 统计数据) | — | — | — | 统计数据 | 官方字典分组占位, 非数据列 | ✗ |
| IndicatorCode | indicator_code | number(10) | N | 指标代码 | [注6] LB=1580, 1=成交量 / 3=持买仓量 / 4=持卖仓量; 本地仅取 3, 4 | ✓ |
| IndicatorName | indicator_name | varchar2(50) | Y | 指标名称 | 持买仓量统计 / 持卖仓量统计 | ✓ |
| IndicatorVolume | volume | number(18,4) | Y | 指标数量(手) | 持买仓量 (indicator_code=3) 或持卖仓量 (indicator_code=4) | ✓ |
| ChangeVolume | volume_change | number(18,4) | Y | 较上期增减量(手) | 与上一交易日同合约同方向同席位比较 | ✓ |
| UpdateTime | — | date | N | 更新时间 | 源库写入时间 | ✗ |
| JSID | — | number(19) | N | JSID | 聚源同步主键 | ✗ |

**本地额外补充** (LEFT JOIN 派生, 不在源表 18 列中):

| 列名(本地) | 类型 | 中文名 | 派生方式 |
|---|---|---|---|
| exchange_name | str | 交易所中文名 | JOIN `CT_SystemConst` LB=1324, exchange_code=20 → 中国金融期货交易所 |

## 备注汇总

- **[注1] ExchangeCode**: 与 `CT_SystemConst.DM` 字段关联, 令 `LB = 1324 AND DM IN (10, 11, 13, 15, 17, 20)`, 得到交易所的具体描述: 10-上海期货交易所, 11-上海国际能源交易中心, 13-大连商品交易所, 15-郑州商品交易所, 17-广州期货交易所, 20-中国金融期货交易所.
- **[注2] ContractInnerCode**: 当为期货合约时, 与期货合约 (`Fut_ContractMain`) 表中的 `ContractInnerCode` 字段进行关联, 得到该期货合约的基础信息; 当为期货品种时, 与期货品种 (`Fut_FuturesContract`) 表中的 `ContractInnerCode` 字段进行关联, 得到该期货品种的基础信息.
- **[注3] ReportPeriod**: 与 `CT_SystemConst.DM` 字段关联, 令 `LB = 1074 AND DM = 5`, 得到数据统计期间的具体描述: 5-日.
- **[注4] MemberInnerCode**: 当合约为期货合约时, 该字段与机构基本资料 (`LC_InstiArchive`) 表中的 `CompanyCode` 关联获取相关信息, 并令 `IfExisted = 1`, 得到会员具体描述; 当合约为品种合约且交易所为 10-上海期货交易所时, 该字段取得机构描述, 具体描述为 6-期货公司和 9-非期货公司.
- **[注5] MemberCode**: 按照交易所披露的会员号入库, 其中期货公司和非期货公司因上海期货交易所无对应的会员号, 聚源自定义其会员号分别为 `JY6` 和 `JY9`. (本地导出仅含 CFFEX, 暂不涉及 JY6/JY9.)
- **[注6] IndicatorCode**: 与 `CT_SystemConst.DM` 字段关联, 令 `LB = 1580`, 得到统计指标的具体描述: 1-成交量统计, 3-持买仓量统计, 4-持卖仓量统计. **本地导出仅保留 3, 4** (持买/持卖), 成交量统计 (1) 未落地.

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是合约 x 方向 x 会员/排名的 OOTV TopN 截面，只披露前 20 席。转 matrix 时必须保留方向/排名/会员维度或先做明确聚合；缺席不等于 0 或退出。
