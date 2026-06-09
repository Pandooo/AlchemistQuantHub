---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: enddate
  symbol_col: secucode
  form: OTV
  field_roles:
    ann_date: infopubldate
    biz_date: enddate
    symbol: secucode
---

# cn_eq_stock_express — A 股业绩快报

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

聚源 LC_FSPerformedLetters (table_id=2266) + LC_STIBPerformLetters (科创板), 上市公司业绩快报核心财务指标。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | LC_FSPerformedLetters (table_id=2266) + LC_STIBPerformLetters (科创板) |
| 导出脚本 | gild_export.py (key=express) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股 (主板+创业板+科创板, 自愿披露, 覆盖率约 20-40%) |
| 时间 | 2003-2026 (STIB 2019 起) |
| 频率 | 事件型, 随业绩快报披露 |

## 3. 数据组织形式

OTV — 一行 = 某股票某报告期某次业绩快报披露版本。按 enddate 年份分区 `{YYYY}.parquet`。
89 个核心财务字段 (营收/利润/EPS/ROE/现金流/权益/总资产) x 6 时态视角 (本期/期末/T-1同期/T-1期末/同比/期初比)。

## 4. 主键与唯一性

业务主键: `(secucode, enddate, infopubldate)`
同一 enddate 多次披露保留所有版本, 用 `ifnew=1` 取最新。
STIB 用 `ifmerged=1` (合并报表), 主板用 `mark=2` (合并未调整)。

## 5. 注意事项

1. 业绩快报为自愿披露, 不可视为全市场截面。
2. 列数年份漂移: 2018 及之前 103 列, 2019-2025 为 105 列 (含 STIB 合并字段)。
3. PIT 切分键为 `infopubldate`, 严禁用 `enddate` 做防未来切分。
4. `OperatingRevenue` 等字段在不同公司可能口径不同 (营业总收入 vs 营业收入 vs 主营收入)。

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 列数 | 103-105 |
| 总行数 | ~30,876 |
| 年文件数 | 24 (2003-2026) |

## 4. 字段表 (105 列, 含 SQL 注入 2 列 + 主表 101 列 + STIB 独有 2 列)

> 列名(本地): parquet 列实际名 (Oracle → pandas 后小写化); `—` 表示该官方列未导出本地.
> 备注列 `[注N]` 对应 §11 备注集, `[STIB-注N]` 指 STIB 字典专属注释, `[注α]` 为 gild_export 通过 JOIN 注入的衍生列.

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `SecuCode` | `secucode` | varchar2(10) | 否 | 证券代码 | [注α] SQL JOIN SecuMain 注入; 沪 600/603/688 深 000/002/300 | 是 |
| `SecuMarket` | `secumarket` | number(10) | 否 | 证券市场代码 | [注α] 83=上交所, 90=深交所; 科创板 (688***) `secumarket=83` | 是 |
| `ID` | `id` | number(19) | 否 | ID |  | 是 |
| `CompanyCode` | `companycode` | number(10) | 否 | 公司代码 | [注1] | 是 |
| `InfoPublDate` | `infopubldate` | date | 否 | 信息发布日期 | PIT 关键字段 | 是 |
| `InfoSource` | `infosource` | varchar2(100) | 否 | 信息来源 | 仅主表; STIB 表无此字段 | 是 |
| `InfoSourceCode` | `infosourcecode` | number(10) | 是 | 信息来源编码 | [注2] | 是 |
| `IFAduit` | `ifaduit` | number(10) | 是 | 是否审计 | [注3] | 是 |
| `EndDate` | `enddate` | date | 否 | 截止日期 | 报告期 | 是 |
| `Mark` | `mark` | number(10) | 否 | 合并调整标志 | [注4] 主表恒为 2; STIB 无此列 → STIB 行 `mark=NaN` | 是 |
| `PeriodMark` | `periodmark` | number(10) | 否 | 日期标志 | [注5] | 是 |
| `IfNew` | `ifnew` | number(10) | 是 | 是否最新 | [注6] | 是 |
| _**本期值** (分组)_ | | | | | | |
| `OperatingRevenue` | `operatingrevenue` | number(19,4) | 是 | 营业总收入/营业收入/主营业务收入(元) | [注7] | 是 |
| `TotalOperatingRevenue` | `totaloperatingrevenue` | number(19,4) | 是 | 营业总收入(元) |  | 是 |
| `OperatingIncome` | `operatingincome` | number(19,4) | 是 | 营业收入(元) |  | 是 |
| `SalesRevenue` | `salesrevenue` | number(19,4) | 是 | 主营业务收入(元) |  | 是 |
| `GrossProfit` | `grossprofit` | number(19,4) | 是 | 主营业务利润(元) | 仅主表; STIB 表无此字段 → STIB 行 NaN | 是 |
| `OperatingProfit` | `operatingprofit` | number(19,4) | 是 | 营业利润(元) |  | 是 |
| `TotalProfit` | `totalprofit` | number(19,4) | 是 | 利润总额(元) |  | 是 |
| `NPParentCompanyOwners` | `npparentcompanyowners` | number(19,4) | 是 | 归属母公司净利润(元) |  | 是 |
| `NetProfitCut` | `netprofitcut` | number(19,4) | 是 | 扣除非经常性损益后归母净利润(元) |  | 是 |
| `BasicEPS` | `basiceps` | number(19,4) | 是 | 基本每股收益 | [注8] | 是 |
| `EPSWeighted` | `epsweighted` | number(19,4) | 是 | 每股收益(加权)(元) |  | 是 |
| `EPSCut` | `epscut` | number(19,4) | 是 | 每股收益(扣除)(元) | [注9] | 是 |
| `EPSCutWeighted` | `epscutweighted` | number(19,4) | 是 | 每股收益(扣除加权)(元) |  | 是 |
| `ROEN` | `roen` | number(18,6) | 是 | 净资产收益率(总)(%) | [注10] | 是 |
| `ROE` | `roe` | number(18,6) | 是 | 净资产收益率(摊薄)(%) | [注11] | 是 |
| `WROE` | `wroe` | number(18,6) | 是 | 净资产收益率(加权)(%) |  | 是 |
| `ROECut` | `roecut` | number(18,6) | 是 | 净资产收益率(扣除摊薄)(%) | [注12] | 是 |
| `ROECutWeighted` | `roecutweighted` | number(18,6) | 是 | 净资产收益率(扣除加权)(%) |  | 是 |
| `NetOperateCashFlowPS` | `netoperatecashflowps` | number(19,4) | 是 | 每股经营活动现金流量净额(元) | [注13] | 是 |
| `NetOperateCashFlow` | `netoperatecashflow` | number(19,4) | 是 | 经营活动现金流量净额(元) |  | 是 |
| _**期末值** (分组)_ | | | | | | |
| `TotalAssets` | `totalassets` | number(19,4) | 是 | 总资产(元) |  | 是 |
| `SEWithoutMI` | `sewithoutmi` | number(19,4) | 是 | 归属母公司普通股股东权益/归属母公司股东权益(元) | [注14] | 是 |
| `SEToParent` | `setoparent` | number(19,4) | 是 | 归属母公司股东权益(元) | [注15] | 是 |
| `CommonSE` | `commonse` | number(19,4) | 是 | 归属母公司普通股股东权益(元) | [注16] | 是 |
| `NAPS` | `naps` | number(19,4) | 是 | 归属母公司普通股每股净资产/归属母公司股东每股净资产(元) | [注17] | 是 |
| `ParentNAPS` | `parentnaps` | number(19,4) | 是 | 归属母公司股东每股净资产(元) | [注18] | 是 |
| `CommonNAPS` | `commonnaps` | number(19,4) | 是 | 归属母公司普通股每股净资产(元) | [注19] | 是 |
| _**上年同期值** (分组)_ | | | | | | |
| `PrimeORLYCP` | `primeorlycp` | number(19,4) | 是 | T-1营业总收入/营业收入/主营业务收入(元) | [注20] | 是 |
| `TotalOperatingReYCP` | `totaloperatingreycp` | number(19,4) | 是 | T-1营业总收入(元) |  | 是 |
| `OperatingRevenueYCP` | `operatingrevenueycp` | number(19,4) | 是 | T-1营业收入(元) |  | 是 |
| `SalesRevenueYCP` | `salesrevenueycp` | number(19,4) | 是 | T-1主营业务收入(元) |  | 是 |
| `GrossProfitLYCP` | `grossprofitlycp` | number(19,4) | 是 | T-1主营业务利润(元) | 仅主表; STIB 行 NaN | 是 |
| `OPLYCP` | `oplycp` | number(19,4) | 是 | T-1营业利润(元) |  | 是 |
| `TotalProfitLYCP` | `totalprofitlycp` | number(19,4) | 是 | T-1利润总额(元) |  | 是 |
| `NPCOwnersLYCP` | `npcownerslycp` | number(19,4) | 是 | T-1归属母公司净利润(元) |  | 是 |
| `NPCutLYCP` | `npcutlycp` | number(19,4) | 是 | T-1扣除非经常性损益后归母净利润(元) |  | 是 |
| `BasicEPSLYCP` | `basicepslycp` | number(19,4) | 是 | T-1基本每股收益(元) |  | 是 |
| `EPSWeightedLYCP` | `epsweightedlycp` | number(19,4) | 是 | T-1每股收益(加权)(元) |  | 是 |
| `EPSCutLYCP` | `epscutlycp` | number(19,4) | 是 | T-1每股收益(扣除)(元) |  | 是 |
| `EPSCutWeightedLYCP` | `epscutweightedlycp` | number(19,4) | 是 | T-1每股收益(扣除加权)(元) |  | 是 |
| `ROENLYCP` | `roenlycp` | number(18,6) | 是 | T-1净资产收益率(总)(%) | [注21] | 是 |
| `ROELYCP` | `roelycp` | number(18,6) | 是 | T-1净资产收益率(摊薄)(%) | [注22] | 是 |
| `WROELYCP` | `wroelycp` | number(18,6) | 是 | T-1净资产收益率(加权)(%) |  | 是 |
| `ROECutLYCP` | `roecutlycp` | number(18,6) | 是 | T-1净资产收益率(扣除摊薄)(%) | [注23] | 是 |
| `ROECutWeightedLYCP` | `roecutweightedlycp` | number(18,6) | 是 | T-1净资产收益率(扣除加权)(%) |  | 是 |
| `NetOpCashFlowPSLYCP` | `netopcashflowpslycp` | number(19,4) | 是 | T-1每股经营活动现金流量净额(元) |  | 是 |
| `NetOCFlowLYCP` | `netocflowlycp` | number(19,4) | 是 | T-1经营活动现金流量净额(元) |  | 是 |
| _**期初值** (分组)_ | | | | | | |
| `TotalAssetsLY` | `totalassetsly` | number(19,4) | 是 | T-1年末总资产(元) |  | 是 |
| `SEWithoutMILY` | `sewithoutmily` | number(19,4) | 是 | T-1年末归属母公司普通股股东权益/T-1年末归属母公司股东权益(元) | [注24] | 是 |
| `SEToParentLY` | `setoparently` | number(19,4) | 是 | T-1年末归属母公司股东权益(元) |  | 是 |
| `CommonSELY` | `commonsely` | number(19,4) | 是 | T-1年末归属母公司普通股股东权益(元) |  | 是 |
| `NetAssetPSLY` | `netassetpsly` | number(19,4) | 是 | T-1年末归属母公司普通股每股净资产/T-1年末归属母公司股东每股净资产(元) | [注25] | 是 |
| `ParentNAPSLY` | `parentnapsly` | number(19,4) | 是 | T-1年末归属母公司股东每股净资产(元) |  | 是 |
| `CommonNAPSLY` | `commonnapsly` | number(19,4) | 是 | T-1年末归属母公司普通股每股净资产(元) |  | 是 |
| _**本期较上年同期比** (分组)_ | | | | | | |
| `ORYOY` | `oryoy` | number(18,6) | 是 | 营业总收入/营业收入/主营业务收入同比(%) | [注26] | 是 |
| `TotalOperatingReYOY` | `totaloperatingreyoy` | number(18,6) | 是 | 营业总收入同比(%) |  | 是 |
| `OperatingReYOY` | `operatingreyoy` | number(18,6) | 是 | 营业收入同比(%) |  | 是 |
| `SalesRevenueYOY` | `salesrevenueyoy` | number(18,6) | 是 | 主营业务收入同比(%) |  | 是 |
| `GrossProfitYOY` | `grossprofityoy` | number(18,6) | 是 | 主营业务利润同比(%) | 仅主表; STIB 行 NaN | 是 |
| `OPYOY` | `opyoy` | number(18,6) | 是 | 营业利润同比(%) |  | 是 |
| `TotalProfitYOY` | `totalprofityoy` | number(18,6) | 是 | 利润总额同比(%) |  | 是 |
| `NPCOwnersYOY` | `npcownersyoy` | number(18,6) | 是 | 归属母公司净利润同比(%) |  | 是 |
| `NetProfitCutYOY` | `netprofitcutyoy` | number(18,6) | 是 | 扣除非经常性损益后归母净利润同比(%) |  | 是 |
| `BasicEPSYOY` | `basicepsyoy` | number(18,6) | 是 | 基本每股收益同比(%) |  | 是 |
| `WEPSYOY` | `wepsyoy` | number(18,6) | 是 | 每股收益(加权)同比(%) |  | 是 |
| `EPSCutYOY` | `epscutyoy` | number(18,6) | 是 | 每股收益(扣除)同比(%) |  | 是 |
| `EPSCutWeightedYOY` | `epscutweightedyoy` | number(18,6) | 是 | 每股收益(扣除加权)同比(%) |  | 是 |
| `ROENYOY` | `roenyoy` | number(18,6) | 是 | 净资产收益率(总)同比(%) | [注27] | 是 |
| `ROENIncrease` | `roenincrease` | number(18,6) | 是 | 净资产收益率(总)同比增减(%) | [注28] | 是 |
| `ROEYOY` | `roeyoy` | number(18,6) | 是 | 净资产收益率(摊薄)同比(%) |  | 是 |
| `ROEIncrease` | `roeincrease` | number(18,6) | 是 | 净资产收益率(摊薄)同比增减(%) |  | 是 |
| `WROEIncrease` | `wroeincrease` | number(18,6) | 是 | 净资产收益率(加权)同比(%) |  | 是 |
| `WROEYOY` | `wroeyoy` | number(18,6) | 是 | 净资产收益率(加权)同比增减(%) |  | 是 |
| `ROECutYOY` | `roecutyoy` | number(18,6) | 是 | 净资产收益率(扣除摊薄)同比(%) |  | 是 |
| `ROECutIncrease` | `roecutincrease` | number(18,6) | 是 | 净资产收益率(扣除摊薄)同比增减(%) |  | 是 |
| `ROECutWeightedYOY` | `roecutweightedyoy` | number(18,6) | 是 | 净资产收益率(扣除加权)同比(%) |  | 是 |
| `WROECutIncrease` | `wroecutincrease` | number(18,6) | 是 | 净资产收益率(扣除加权)同比增减(%) |  | 是 |
| `NetOCFlowPSYOY` | `netocflowpsyoy` | number(18,6) | 是 | 每股经营活动现金流量净额同比(%) |  | 是 |
| `NetOCFlowYOY` | `netocflowyoy` | number(18,6) | 是 | 经营活动现金流量净额同比(%) |  | 是 |
| _**期末较期初比** (分组)_ | | | | | | |
| `TotalAssetToBOY` | `totalassettoboy` | number(18,6) | 是 | 总资产较期初比(%) |  | 是 |
| `SEWithoutMIToOpening` | `sewithoutmitoopening` | number(18,6) | 是 | 归属母公司普通股股东权益较期初比/归属母公司股东权益较期初比(%) | [注29] | 是 |
| `SEToParentToBOY` | `setoparenttoboy` | number(18,6) | 是 | 归属母公司股东权益较期初比(%) |  | 是 |
| `CommonSEToBOY` | `commonsetoboy` | number(18,6) | 是 | 归属母公司普通股股东权益较期初比(%) |  | 是 |
| `NAPSToBOY` | `napstoboy` | number(18,6) | 是 | 每股净资产较期初比(%) | [注30] | 是 |
| `ParentNAPSToBOY` | `parentnapstoboy` | number(18,6) | 是 | 归属母公司股东权益每股净资产较期初比(%) |  | 是 |
| `CommonNAPSToBOY` | `commonnapstoboy` | number(18,6) | 是 | 归属母公司普通股每股净资产较期初比(%) |  | 是 |
| `InsertTime` | `inserttime` | date | 否 | 发布时间 (聚源入库时间) |  | 是 |
| `UpdateTime` | `updatetime` | date | 否 | 更新日期 (聚源更新时间) |  | 是 |
| `JSID` | `jsid` | number(19) | 否 | JSID (聚源内部主键) |  | 是 |
| `AnnouncementTag` | `announcementtag` | number(10) | 是 | 公告标签 | 已废弃, 仅主表有 | 是 |
| `TotalShares` | `totalshares` | number(19,4) | 是 | 总股本(股) |  | 是 |
| _**STIB 独有字段** (主表无, 由 STIB backfill 合并入)_ | | | | | | |
| `IfMerged` | `ifmerged` | number(10) | 否 | 合并标志 | [STIB-注4] 1=合并报表 / 2=母公司报表 (STIB 行有值; 主板行 NaN) | 是 |
| `AID` | `aid` | number(19) | 是 | 公告ID | 仅 STIB (主表行 NaN) | 是 |

**字段覆盖审计**:
- 主表官方 101 列 → 本地全部导出 (无遗漏)
- STIB 官方 97 列 → 与主表交集 95 列 + STIB 独有 `ifmerged` / `aid` 2 列, 全部导出
- 主表独有 (STIB 无): `mark`, `infosource`, `grossprofit` / `grossprofitlycp` / `grossprofityoy` (主营业务利润系列), `announcementtag`
- STIB 行在这些主表独有列上为 NaN, 反之主板行在 `ifmerged` / `aid` 上为 NaN
