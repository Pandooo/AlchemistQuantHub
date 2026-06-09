---
matrix_schema:
  ann_date_col: tradingday
  biz_date_col: tradingday
  symbol_col: secucode
  form: OTV
  field_roles:
    ann_date: tradingday
    biz_date: tradingday
    symbol: secucode
---

# cn_eq_stock_valuation_1d — A 股每日估值指标

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

A 股上市公司每日估值快照, 覆盖市值 (TotalMV / NegotiableMV)、PE (静态/TTM/扣非/动态)、PB、PS、PCF、股息率、企业价值倍数等 24 个核心估值口径. 来源 LC_DIndicesForValuation (主板) + LC_STIBDIndiForValue (科创板), 导出阶段已按年合并.

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | LC_DIndicesForValuation (table_id=276) + LC_STIBDIndiForValue (table_id=2508) |
| 导出脚本 | gild_export.py (key=valuation_1d, stib_sql_fn=_sql_stib_valuation_1d) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 沪深 A 股 (含科创板), SecuCategory=1, SecuMarket IN (83, 90) |
| 时间 | 1990-12-19 至今, 科创板 2019-07-22 起 |
| 频率 | 日频 (交易日) |

## 3. 数据组织形式

OTTV (Object x Time x Type x Value) — 个股 x 交易日 x 24 个估值类型横向展开, 按年分区. 每行一个 (secucode, tradingday) 的多列估值快照.

## 4. 目录结构

    cn_eq_stock_valuation_1d/
    ├── 1990.parquet ~ 2026.parquet   # 按 tradingday 年份分区, 27 列
    ├── 2027.parquet                  # 未来占位 (极少行)
    ├── incr.parquet                  # 增量缓冲
    └── README.md

## 5. 主键与唯一性

业务主键: `(secucode, exchange, tradingday)`

实测 2020 / 2024 年度分区在该主键上零重复.

## 6. 注意事项

1. 科创板与主表的股息率 LYR / TTM 命名规则互换, gild_export.py 已通过 SQL AS 强制对齐到主表语义, parquet 内含义统一
2. 早期年份 (1990-1993) 数据量小, peg / evtoebitda / dividendratio 等衍生类字段大量缺失
3. pettmcut 在新上市不足 4 个季度的股票上为 NaN
4. totalmv vs totalmv2: 前者按收盘价 x 总股本, 后者对未流通部分按每股净资产估值
5. 2027.parquet 仅含极少占位行, 不应直接消费
6. 官方主表 51 列, 本地导出 27 列 (25 个原表列 + 2 个派生 secucode/exchange)
7. STIB 在 gild_export.py 单元配置 stib_sql_fn 内同执行链合并, 无后置脚本 (旧版 gild_starboard_backfill/merge 已废弃)
8. evtoebitda 在 EBITDA <= 0 或未披露时为 NaN

## 7. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 (2024) | 1,869,693 |
| 行数 (2020) | 1,432,651 |
| 列数 | 27 |
| 个股数 (2024) | 5,173 (含科创板 581 只, 209,727 行) |
| 低填充率字段 | PEG 71.29% / DividendRatio 71.35% / EVToEBITDA 98.30% |

## 6. 字段定义

> 列名(本地) 为 Oracle 默认下划线小写化后的 parquet 列名 (聚源原列名 → 本地 `xgxh`/`forwardpeqa` 等)。
> "是否导出" 列说明该官方字段是否通过 `_sql_valuation_1d` / `_sql_stib_valuation_1d` 进入本地 parquet。

### 6.1 主表 LC_DIndicesForValuation (51 列, 主板/创业板/中小板)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | N | ID | — | ✗ |
| InnerCode | — | number(10) | N | 证券内部编码 | JOIN SecuMain 用 | ✗ (转 secucode/exchange) |
| TradingDay | tradingday | date | N | 交易日 | — | ✓ |
| TotalMV | totalmv | number(19,4) | Y | 总市值 | [注1] | ✓ |
| TotalMV2 | totalmv2 | number(18,4) | Y | 公司总市值 | [注2] | ✓ |
| TotalASMV | totalasmv | number(18,4) | Y | A/B 股总市值 | [注3] | ✓ |
| NegotiableMV | negotiablemv | number(19,4) | Y | A/B 股流通市值 | [注4] | ✓ |
| PELYR | pelyr | number(18,4) | Y | 静态市盈率 | [注5] | ✓ |
| PE | pe | number(18,4) | Y | 滚动市盈率 | [注6] | ✓ |
| PETTMCut | pettmcut | number(18,4) | Y | 扣非后滚动市盈率 | [注7] | ✓ |
| ForwardPEQA | forwardpeqa | number(18,4) | Y | 动态市盈率_季度外推 | [注8] | ✓ |
| ForwardPEHR | forwardpehr | number(18,4) | Y | 动态市盈率_历史占比 | [注9] | ✓ |
| PEG | peg | number(18,4) | Y | PEG | [注10] | ✓ |
| PETTMToORRate | — | number(18,4) | Y | 滚动市盈率/营业收入三年复合增长率 | [注11] | ✗ |
| PB | pb | number(18,4) | Y | 市净率 MRQ | [注12] | ✓ |
| PBLF | pblf | number(18,4) | Y | 市净率 LF | [注13] | ✓ |
| PCF | pcf | number(18,4) | Y | 静态市现率(经营现金流) | [注14] | ✓ |
| PCFTTM | pcfttm | number(18,4) | Y | 滚动市现率(经营现金流) | [注15] | ✓ |
| ForwardPCFQA | — | number(18,4) | Y | 动态市现率(经营现金流)_季度外推 | [注16] | ✗ |
| ForwardPCFHR | — | number(18,4) | Y | 动态市现率(经营现金流)_历史占比 | [注17] | ✗ |
| PCFS | pcfs | number(18,4) | Y | 静态市现率(现金流净额) | [注18] | ✓ |
| PCFSTTM | pcfsttm | number(18,4) | Y | 滚动市现率(现金流净额) | [注19] | ✓ |
| ForwardPCFSQA | — | number(18,4) | Y | 动态市现率(现金流净额)_季度外推 | [注20] | ✗ |
| ForwardPCFSHR | — | number(18,4) | Y | 动态市现率(现金流净额)_历史占比 | [注21] | ✗ |
| PS | ps | number(18,4) | Y | 静态市销率 | [注22] | ✓ |
| PSTTM | psttm | number(18,4) | Y | 滚动市销率 | [注23] | ✓ |
| ForwardPSQA | — | number(18,4) | Y | 动态市销率_季度外推 | [注24] | ✗ |
| ForwardPSHR | — | number(18,4) | Y | 动态市销率_历史占比 | [注25] | ✗ |
| DividendRatioLYR | dividendratiolyr | number(9,6) | Y | 静态股息率% | [注26] | ✓ |
| DividendRatioLYR2 | — | number(18,4) | Y | 静态股息率(报告期)% | [注27] | ✗ |
| DividendRatio | dividendratio | number(9,6) | Y | 滚动股息率% | [注28] | ✓ |
| DividendRatio2 | — | number(18,4) | Y | 滚动股息率(报告期)% | [注29] | ✗ |
| EnterpriseValueW | enterprisevaluew | number(19,4) | Y | 企业价值(含货币资金) | [注30] | ✓ |
| EnterpriseValueN | enterprisevaluen | number(19,4) | Y | 企业价值(剔除货币资金) | [注31] | ✓ |
| EVToEBITDA | evtoebitda | number(18,4) | Y | 企业价值倍数(剔除货币资金) | [注32] | ✓ |
| EVToOR | evtoor | number(18,4) | Y | 企业价值(剔除货币资金)/营业收入 | [注33] | ✓ |
| EVToFCFF | — | number(18,4) | Y | 企业价值(剔除货币资金)/企业自由现金流 | [注34] | ✗ |
| EVToCFO | — | number(18,4) | Y | 企业价值(剔除货币资金)/经营现金流 | [注35] | ✗ |
| EVToGP | — | number(18,4) | Y | 企业价值(剔除货币资金)/毛利 | [注36] | ✗ |
| EVToEBITDARANDD | — | number(18,4) | Y | 企业价值(剔除货币资金)/(EBITDA+研发费用) | [注37] | ✗ |
| PER | — | number(18,4) | Y | 总市值/研发支出前利润 | [注38] | ✗ |
| TotalMVToRANDD | — | number(18,4) | Y | 总市值/研发费用 | [注39] | ✗ |
| MarketValueToDebt1 | — | number(18,4) | Y | 总市值/总负债 | [注40] | ✗ |
| MarketValueToDebt2 | — | number(18,4) | Y | 公司总市值/总负债 | [注41] | ✗ |
| DebtToAssetValue1 | — | number(18,4) | Y | 总负债/总资产市值 | [注42] | ✗ |
| DebtToAssetValue2 | — | number(18,4) | Y | 总负债/公司总资产市值 | [注43] | ✗ |
| MVA | — | number(18,4) | Y | 市场附加价值(元) | [注44] | ✗ |
| FloatMVA | — | number(18,4) | Y | 流通盘市场附加价值(元) | [注45] | ✗ |
| InsertTime | — | date | Y | 发布时间 | — | ✗ |
| UpdateTime | — | date | N | 更新时间 | — | ✗ |
| JSID | — | number(19) | N | JSID | — | ✗ |

派生列 (`SecuMain` JOIN 产出, 非原表列):

| 派生列 | 来源 | 说明 |
|---|---|---|
| `secucode` | `SecuMain.SecuCode` | 6 位证券代码 |
| `exchange` | `SecuMain.SecuMarket` | 83 → `SH`, 90 → `SZ` (其他过滤) |

**导出统计**: 主表官方 51 列 + SecuMain 派生 2 列 = 53 可见字段; 本地导出 **27 列** (`secucode`/`exchange` + 25 个原表列 — 不含 ID/InnerCode/InsertTime/UpdateTime/JSID/26 个未取业务列)。

### 6.2 科创板 LC_STIBDIndiForValue (51 列)

科创板表与主表 schema 高度对称, 仅以下列**官方命名差异**, 通过 `_sql_stib_valuation_1d` SQL 内 `AS` 别名对齐到主表口径:

| 主表官方列名 | 科创板官方列名 | 本地列名 | 备注 |
|---|---|---|---|
| `PE` (滚动市盈率) | `PETTM` | `pe` | 科创板原列 `PETTM` 在 SQL 中 `AS PE` |
| `DividendRatioLYR` (静态股息率%) | `DividendRatio` | `dividendratiolyr` | — |
| `DividendRatio` (滚动股息率%) | `DividendRatioTTM` | `dividendratio` | 科创板原列 `DividendRatioTTM` `AS DividendRatioLYR` 等价对齐 (注意名称易混淆, 实际 SQL 是 `t.DividendRatioTTM AS DividendRatioLYR` + `t.DividendRatio`(科创板含义=主表LYR), 字段语义按列名对齐) |
| `DividendRatioLYR2` | `DividendRatio2` | — | 未导出 |
| `DividendRatio2` | `DividendRatioTTM2` | — | 未导出 |

> ⚠ 科创板与主表的"股息率 LYR / TTM"命名规则**互换** — 主表 `DividendRatioLYR` 静态 / `DividendRatio` 滚动; 科创板
> `DividendRatio` 静态 / `DividendRatioTTM` 滚动。`gild_export.py` 内已通过 SQL `AS` 强制对齐到主表语义
> (`t.DividendRatioTTM AS DividendRatioLYR`), 因此 parquet 内 `dividendratiolyr` 与 `dividendratio` 含义统一,
> 不需消费方区分主板/科创板。

其他 48 列 (TotalMV / TotalMV2 / PB / PBLF / PCF / EVToXXX / MVA / 各类 Forward 衍生) 主板与科创板**字段名完全一致**,
未导出列同 §6.1 表中 ✗ 列。

### 6.3 备注库 (注1–注45)

下列释义直接来自官方字典 `remark` 字段, 适用于主表 / 科创板 (同备注号同义)。

- **[注1] 总市值 (TotalMV)** = 当日收盘价 × 最新总股本
- **[注2] 公司总市值 (TotalMV2)** = A股收盘价×A股合计 + B股收盘价×B股合计×人民币外汇牌价 + H股收盘价×H股合计×人民币外汇牌价 + 每股净资产×(总股本 − A股合计 − B股合计 − H股合计)
- **[注3] A/B 股总市值 (TotalASMV)** = A股: A股收盘价×A股合计; B股: B股收盘价×B股合计×人民币外汇牌价
- **[注4] A/B 股流通市值 (NegotiableMV)** = A股: A股收盘价×流通A股; B股: B股收盘价×流通B股×人民币外汇牌价
- **[注5] 静态市盈率 (PELYR)** = 总市值 / 去年净利润 (总市值同注1)
- **[注6] 滚动市盈率 (PE)** = 总市值 / 最近四个季度净利润之和
- **[注7] 扣非后滚动市盈率 (PETTMCut)** = 总市值 / 最近四个季度扣除非经常性损益后净利润之和
- **[注8] 动态市盈率_季度外推 (ForwardPEQA)** = 总市值 / (最新报告期净利润 × S), S = {Q1:4, H1:2, Q3:4/3, Y:1}
- **[注9] 动态市盈率_历史占比 (ForwardPEHR)** = 总市值 / (最新报告期净利润 / 近三年同期占年报均值)
- **[注10] PEG** = 市盈率TTM / {POWER[1 + (本期EPS − 基期EPS)/ABS(基期EPS), 1/3] − 1}; 基期 = 三年前同期; 基期 EPS 为 0/空 → 空; 本期 EPS < 0 且 ≤ 基期 → 空
- **[注11] PETTMToORRate** = 市盈率TTM / {POWER[1 + (本期OR_TTM − 基期OR_TTM)/ABS(基期OR_TTM), 1/3] − 1} (本地未导出)
- **[注12] 市净率MRQ (PB)** = 股票市值 / 最新定报净资产 (定期报告)
- **[注13] 市净率LF (PBLF)** = 股票市值 / 最新公告净资产 (含临时公告)
- **[注14] 静态市现率(经营现金流) (PCF)** = 总市值 / 去年经营现金流量净额
- **[注15] 滚动市现率(经营现金流) (PCFTTM)** = 总市值 / 最近四个季度经营现金流量净额
- **[注16] ForwardPCFQA** = 总市值 / (最新报告期经营现金流量净额 × S) (本地未导出)
- **[注17] ForwardPCFHR** = 总市值 / (最新报告期经营现金流量净额 / 近三年同期占年报均值) (本地未导出)
- **[注18] 静态市现率(现金流净额) (PCFS)** = 总市值 / 去年现金及现金等价物净增加额
- **[注19] 滚动市现率(现金流净额) (PCFSTTM)** = 总市值 / 最近四个季度现金及现金等价物净增加额
- **[注20] ForwardPCFSQA** (本地未导出)
- **[注21] ForwardPCFSHR** (本地未导出)
- **[注22] 静态市销率 (PS)** = 总市值 / 去年营业收入
- **[注23] 滚动市销率 (PSTTM)** = 总市值 / 最近四个季度营业收入之和
- **[注24] ForwardPSQA** (本地未导出)
- **[注25] ForwardPSHR** (本地未导出)
- **[注26] 静态股息率 (DividendRatioLYR)** = (去年公司派现合计 / 总市值) × 100 (实际除权除息日落在去年期间的派现)
- **[注27] 静态股息率(报告期) (DividendRatioLYR2)** (本地未导出, 按报告期截止日落在去年期间)
- **[注28] 滚动股息率 (DividendRatio)** = (近 12 个月派现合计 / 总市值) × 100 (实际除权除息日落在近 12 个月内且分红期间 ≤ 12 月)
- **[注29] 滚动股息率(报告期) (DividendRatio2)** (本地未导出)
- **[注30] 企业价值(含货币资金) (EnterpriseValueW)** = 公司总市值 + 负债合计 − 无息流动负债 − 无息非流动负债
- **[注31] 企业价值(剔除货币资金) (EnterpriseValueN)** = 公司总市值 + 负债合计 − 无息流动负债 − 无息非流动负债 − 货币资金
- **[注32] 企业价值倍数(剔除货币资金) (EVToEBITDA)** = EV(剔除货币资金) / 去年息税折旧摊销前利润
- **[注33] EVToOR** = EV(剔除货币资金) / 去年营业收入
- **[注34] EVToFCFF** (本地未导出)
- **[注35] EVToCFO** (本地未导出)
- **[注36] EVToGP** (本地未导出)
- **[注37] EVToEBITDARANDD** (本地未导出)
- **[注38] PER** = 总市值 / (去年净利润 + 去年研发费用) (本地未导出)
- **[注39] TotalMVToRANDD** = 总市值 / 去年研发费用 (本地未导出)
- **[注40] MarketValueToDebt1** = 总市值 / 最新报告期总负债 (本地未导出)
- **[注41] MarketValueToDebt2** = 公司总市值 / 最新报告期总负债 (本地未导出)
- **[注42] DebtToAssetValue1** = 最新报告期总负债 / (总负债 + 总市值) (本地未导出)
- **[注43] DebtToAssetValue2** = 最新报告期总负债 / (总负债 + 公司总市值) (本地未导出)
- **[注44] MVA** = 公司总市值 − 最新报告期净资产 (本地未导出)
- **[注45] FloatMVA** = 公司流通市值 − 公司流通资产总值 (本地未导出)
