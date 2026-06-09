---
matrix_schema:
  symbol_col: secucode
  form: OV
  field_roles:
    symbol: secucode
---

# hk_eq_stock_dividend

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

港股 (主板 + 创业板) **个股分红方案明细** — 一行 = 一只港股在某次分配报告期 (中期 / 年度 / 特别) 下的一条分红方案. 含每股股息 (普通 / 特别) 的港币原币与折合两套字段, 关键日期 (公告日 / 除净日 / 登记日 / 派息日), 适用于复权因子构建、股息率因子、"一次性伪高股息陷阱" 识别等场景.

来源聚源 JYDB:
- 主表 `HK_Dividend` (港股分红, table_id=685, 1999-03-31 至今, 日更新)
- 关联 `HK_SecuMain` (取 `SecuCode` / `SecuAbbr` / `CompanyCode`)

## 1. 数据来源

| 项 | 值 |
|---|---|
| 聚源主表 | HK_Dividend (table_id=685, 港股分红) |
| 聚源辅表 | HK_SecuMain (取港股交易代码 / 简称 / 公司码) |
| 数据字典 | https://dd.gildata.com/#/tableShow/685/column |
| 搬运方式 | `auto-data` plugin → `gild` skill: `gild_export.py` (key=`hk_stock_dividend`, `_sql_hk_stock_dividend`) → `gild_import.py` (snapshot, 全量覆盖) |
| 落地表 | `.data/raw/gild/hk_eq_stock_dividend/all.parquet` |
| WHERE 子句 | `HK_Dividend.IfDividend=1 AND HK_Dividend.Process=3131 AND (EndDate IS NULL OR EndDate >= 1996-01-01)` (仅取实际分红 + 方案实施 + 历史截尾) |
| since_col | `d.XGRQ` (HK_Dividend 行更新时间, 用于增量) |
| 备份/版本 | 无 (snapshot, 全量覆盖) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 港股 (主板 + 创业板), 所有上市港股个股 (`HK_SecuMain` 全表 InnerCode) |
| 时间 | `initialinfopubldate` 跨度 1999-04-09 ~ 2026-04-29; `exdate` 跨度 1999-05-17 ~ 2026-05-13; `dividendpayabledate` 最远到 2026-07-24 (含已公告但尚未除净 / 派发的未来事件) |
| 实体 | 2,474 只港股 (按 `secucode` 计) / 2,390 个公司主体 (按 `companycode` 计) — 部分公司多种类股票独立成行 |
| 事件 | 仅 **已实施的真实分红** (`IfDividend=1` AND `Process=3131` 方案实施); 预案 / 未实施终止 / 股东大会通过未实施 / 股东大会否决 等阶段记录已在 SQL 过滤 |
| 阶段 | 唯一阶段 `方案实施` (Process=3131); 同一财政年度可能因中期 / 年度 / 季度 / 特别分配独立成行 |

## 3. 数据组织形式

**OTV (Object × 除息日 × Value)** — 事件流, 一行 = 一只港股的一次分红方案:
- **Object** = `secucode` (港股 5 位交易代码, 如 `00001` 长和) — 同一公司不同类股票各占独立 `secucode` (含 `innercode` / `companycode` 三套主键, 可按需 JOIN)
- **Time** = `exdate` (除净日) — 价格除权口径基准日, 100% 覆盖; PIT 消费时应以 `initialinfopubldate` (首次公告日, 100% 覆盖) 截断, 不能直接以 `exdate` 作为可知日
- **Value** = `cashdividendpshkd` (普通现金, 港币/股) + `specialdividendpshkd` (特别股息, 港币/股) + `totalcashdividend` (派现总额, 见 `totcashdivunit` 标识币种) + 红股 / 转增 / 实物 / 以股代息系列字段

**snapshot 类型** (`gild_export` 配置 `type=snapshot`): 全表覆盖式更新, 历史方案可能因港交所更正公告而被回填修改, **非 append-only**.

## 4. 字段映射 (全量, 完整对齐聚源数据字典)

HK_Dividend 官方共 68 字段 (含 6 个章节标题占位); 本地导出 32 列 (来源 28 字段 + 3 个由 HK_SecuMain 派生 `secucode / secuabbr / companycode` + 1 个 `Statement` 截断到 2000 字符). 未导出 33 个字段 (内部主键 ID / JSID / XGRQ / 系列衍生日期 / 原始披露字段冗余项等).

### 5.1 章节: 基础键 + 时点信息 + 进程

| 列名 (官方) | 列名 (本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | N | ID | 内部主键 | ❌ |
| InnerCode | innercode | number(10) | N | 内部编码 | [注1] 与 `HK_SecuMain.InnerCode` 关联, 本地保留 (与 `secucode` / `companycode` 三套主键并存) | ✅ |
| HK_SecuMain.SecuCode | secucode | varchar2 | N | 港股交易代码 | 5 位港股代码 (含前导零, 如 `00001`) | ✅ |
| HK_SecuMain.SecuAbbr | secuabbr | varchar2 | Y | 港股简称 | 含中文/英文混合 (如 `长和`, `腾讯控股`) | ✅ |
| HK_SecuMain.CompanyCode | companycode | number(10) | N | 公司编码 | 公司主体码, 多种类股票共享 | ✅ |
| InitialInfoPublDate | initialinfopubldate | date | N | 首次信息发布日期 | **PIT 截断推荐字段**, 100% 覆盖 (本地观测) | ✅ |
| Process | process | number(10) | Y | 事件进程 | [注2] 1001-预案 / 1016-未实施终止 / 3121-股东大会通过 / 3125-股东大会否决 / 3131-方案实施; **本地全部 = 3131** (SQL 已过滤) | ✅ |
| DMPublDate | — | date | Y | 董事会公告日 | 远端 value_rate=100%, 未在 SQL 中 SELECT | ❌ |
| DMSignDate | — | date | Y | 董事会公告签署日 | 未导出 | ❌ |
| SMDeciPublDate | — | date | Y | 股东大会公告日 | 远端 value_rate=15.55%, 未导出 | ❌ |
| ListingPublDate | — | date | Y | 上市文件通告日(通函) | 远端 value_rate=13.07%, 未导出 | ❌ |

### 5.2 章节: 基本属性 (分配维度)

| 列名 (官方) | 列名 (本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| EndDate | enddate | date | N | 截止日期 | 分配会计期截止日, 100% 覆盖, 跨度 1998-12-31 ~ 2026-04-02 | ✅ |
| AssReportType | assreporttype | number(10) | N | 分配报告类型 | [注3] 1-中期 / 2-年度 / 3~6-季度 (Q1~Q4) / 7-第二次中期 / 8-特别; 本地分布 年度 60% / 中期 34% / 特别 3.5% / 其余 6 项 ~2.5% | ✅ |
| DividendPeriod | dividendperiod | number(10) | N | 股息期间 | [注4] 1-12 为月数, 6-半年度, 12-年度, 90-季度, 99-其他; 本地众数 6 (半年度) / 12 (年度) | ✅ |
| FiscalYear | fiscalyear | date | N | 财政年度 | 财年标识日 (通常为年末或半年末), 跨度 1998-12-31 ~ 2027-03-31 | ✅ |
| IfDividend | ifdividend | number(10) | N | 是否分红 | [注5] 0-否 / 1-是; **SQL 已过滤 = 1**, 本地全部 = 1 | ✅ |

### 5.3 章节: 分红方案 (方案文字 + 红股 / 转增 / 实物 / 认购权)

| 列名 (官方) | 列名 (本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| DividendType | dividendtype | number(10) | Y | 分红方式 | 远端无 remark, 本地实测 **100% 空** (字段保留待将来填充) | ✅ |
| PriDividendUnit | — | number(10) | Y | 原始披露股息单位 | [注6] 远端 value_rate=30.69%, 未在 SQL 中 SELECT | ❌ |
| DefaultDividendUnit | — | number(10) | Y | 公司预设派发股息单位 | [注7] 远端 value_rate=30.69%, 未导出 | ❌ |
| DividendUnit | dividendunit | number(10) | Y | 股息单位 | [注8] CT_SystemConst LB=1068 币种代码: 1100-港元 (本地最常见, 70.9%) / 1420-人民币 (21.5%) / 1000-美元 (4.2%) / 1320-新加坡元 / 5010-加拿大元 / 1160-日元 等; **决定 `cashdividendps` 与 `specialdividendps` 的派息币种** | ✅ |
| CashDividendPS | cashdividendps | number(18,8) | Y | 1) 每股股息 (1派X元) | [注9] **原始派息币种** (单位由 `dividendunit` 决定), 多币种派息时优先展示非港元; 本地覆盖 94.9% | ✅ |
| OtherOption | — | number(10) | Y | -其他选择方式 | [注10] 101-以股代息, 远端 value_rate=1.6%, 未导出 | ❌ |
| SpecialDividendPS | specialdividendps | number(18,8) | Y | 每股特别股息 (1派X元) | [注11] 同 `cashdividendps`, 原始币种; 本地覆盖 8.4% — **识别一次性大额特别股息的关键字段** | ✅ |
| SpecialDividendSubstitute | — | number(10) | Y | -特别股息替代方式 | [注12] 30-实物分派 / 101-以股代息, 远端 value_rate=0.06%, 未导出 | ❌ |
| ShareDividendRateX | sharedividendratex | number(20,10) | Y | 2) 送红股比例 (X送Y)-X | 红股分子, 远端 value_rate=0.57% | ✅ |
| ShareDividendRateY | sharedividendratey | number(20,10) | Y | -送红股比例 (X送Y)-Y | 红股分母 | ✅ |
| WarrantDividendRateX | — | number(20,10) | Y | 3) 送红利认股证比例 (X送Y)-X | 远端 value_rate=0.2%, 未导出 | ❌ |
| WarrantDividendRateY | — | number(20,10) | Y | -送红利认股证比例 (X送Y)-Y | 未导出 | ❌ |
| PhysicalDividendRateX | — | number(20,10) | Y | 4) 派实物比例 (X送Y)-X | 远端 value_rate=0.2%, 未导出 | ❌ |
| PhysicalDividendRateY | — | number(20,10) | Y | -派实物比例 (X送Y)-Y | 未导出 | ❌ |
| TransferRatX | transferratx | number(20,10) | Y | 5) 转增比例 (X转增Y)-X | 转增分子, 远端 value_rate=0.07% | ✅ |
| TransferRatY | transferraty | number(20,10) | Y | -转增比例 (X转增Y)-Y | 转增分母 | ✅ |
| RightDividendRateX | — | number(20,10) | Y | 6) 派认购权比例 (X送Y)-X | 远端 value_rate=0.1%, 未导出 | ❌ |
| RightDividendRateY | — | number(20,10) | Y | -派认购权比例 (X送Y)-Y | 未导出 | ❌ |
| Statement | statement | varchar2(500) | Y | 方案说明 | 自由文本说明 (如 `中期息0.33港元`, `末期息每股1.05港元`), SQL 用 `DBMS_LOB.SUBSTR(d.Statement, 2000, 1)` 截断到 2000 字符; 本地 100% 覆盖 | ✅ |

### 5.4 章节: 分红数据 (港币口径 + 派现总额 + 红股总数 + 关联公司)

| 列名 (官方) | 列名 (本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| CashDividendPSHKD | cashdividendpshkd | number(18,10) | Y | 每股股息 (港元) | **港币口径的普通现金股息**, 主要消费字段 (统一币种便于计算股息率); 本地覆盖 94.9% (与 `cashdividendps` 同步) | ✅ |
| SpecialDividendPSHKD | specialdividendpshkd | number(18,10) | Y | 每股特别股息 (港元) | **港币口径的特别股息**, 本地覆盖 8.4%; **识别 "伪高股息陷阱" 的关键 — 特别股息一次性派发会拉高 LTM 股息率, 不应计入持续股息能力** | ✅ |
| TotalCashDividend | totalcashdividend | number(19,4) | Y | 派现总额 (元) | [注13] 多币种派息时优先非港元, 单币种时直接是该币种; 派息币种由 `totcashdivunit` 决定; 本地覆盖 96.9% | ✅ |
| TotCashDivUnit | totcashdivunit | number(10) | Y | 派现总额币种 | [注14] 同 `dividendunit` 编码表; 本地分布: 1100-港元 67.3% / 1420-人民币 24.7% / 1000-美元 4.7% / 5010-加元 / 1160-日元 等 | ✅ |
| DividendBase | — | number(10) | Y | 派发基准 | [注15] 10-已发行股份 / 20-供股新股 / 30-拆细后新股 等, 远端 value_rate=0.82%, 未导出 | ❌ |
| DividendBaseShares | dividendbaseshares | number(18,2) | Y | 派发基准股数 (股) | 派现基础股本, 远端 value_rate=31.07% | ✅ |
| TotalShareDividend | — | number(18,2) | Y | 红股总股数 (股) | 远端 value_rate=0.55%, 未导出 | ❌ |
| TotalWarrantDividend | — | number(18,2) | Y | 红利认股证总份数 (股) | 远端 value_rate=0.19%, 未导出 | ❌ |
| WarrantSubscribingPrice | — | number(19,4) | Y | 红利认股证认购价 (元) | 远端 value_rate=0.19%, 未导出 | ❌ |
| TransferTotShares | — | number(18,2) | Y | 转增总股数 (股) | 远端 value_rate=0.07%, 未导出 | ❌ |
| PhysicalRefInnerCode | physicalrefinnercode | number(10) | Y | 实物分派相关公司内码 | [注16] 与 `HK_SecuMain.InnerCode` 关联, 实物分派情景下指向被分派标的公司; 远端 value_rate=0.22% | ✅ |
| PhysicalRefFirmCode | — | varchar2(200) | Y | 实物分派相关公司名称 | 远端 value_rate=0.29%, 未导出 | ❌ |

### 5.5 章节: 分红日期安排

| 列名 (官方) | 列名 (本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| LastTradeDay | lasttradeday | date | Y | 最后买卖日 | 含权交易最后日, 远端 value_rate=0.96%; **本地实测稀疏 ~3.0% 覆盖** | ✅ |
| ExDate | exdate | date | Y | 除净日 | 价格除权口径基准日, **OTV 的 Time 维度**, 远端 value_rate=31.38% **本地实测 100% 覆盖** (因 `Process=3131 AND IfDividend=1` 隐式收敛) | ✅ |
| RecordDate | recorddate | date | Y | 股权登记日 | 远端 value_rate=31.38%, 本地实测 100% 覆盖 | ✅ |
| TransferBeginDate | — | date | Y | 截止过户首日 | 远端 value_rate=29.94%, 未导出 | ❌ |
| TransferEndDate | — | date | Y | 截止过户末日 | 未导出 | ❌ |
| CancelDividendDate | — | date | Y | 决定取消分红日 | 远端 value_rate=0.09%, 未导出 | ❌ |
| DividendPayableDate | dividendpayabledate | date | Y | 股息应付日 (派息日) | 远端 value_rate=30.15%, 本地覆盖 96.2% (含 2026-07 未来日期) | ✅ |
| PayoutDate | — | date | Y | 红股寄发日 | 远端 value_rate=0.76%, 未导出 | ❌ |
| ShareDiviListingDate | — | date | Y | 红股买卖日 (上市日) | 远端 value_rate=0.75%, 未导出 | ❌ |
| PhysicalRefDeliverDay | — | date | Y | 实物分派相关公司股票寄发日 | 远端 value_rate=0.27%, 未导出 | ❌ |
| PhysicalRefListDay | — | date | Y | 实物分派相关公司股票上市日 | 远端 value_rate=0.14%, 未导出 | ❌ |

### 5.6 章节: 以股代息

| 列名 (官方) | 列名 (本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ScripDividendIssuePrice | scripdividendissueprice | number(19,4) | Y | 以股代息发行价格 (元) | 远端 value_rate=1.43% | ✅ |
| ScripDividendPayoutDate | — | date | Y | 以股代息股份寄发日 | 远端 value_rate=1.44%, 未导出 | ❌ |
| ScripDividendListingDate | — | date | Y | 以股代息股份上市日 | 远端 value_rate=1.39%, 未导出 | ❌ |
| ScripDividendSum | — | number(18,2) | Y | 发行以股代息股数 (股) | 远端 value_rate=1.22%, 未导出 | ❌ |

### 5.7 章节: 系统字段 + 原始披露冗余

| 列名 (官方) | 列名 (本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| InsertTime | inserttime | date | Y | 发布时间 | 入库时间戳 (datetime, 跨度 2005-09 ~ 当前), 100% 覆盖 | ✅ |
| XGRQ | — | date | N | 更新日期 | 增量取数游标 (`since_col=d.XGRQ`), 不落地 parquet | ❌ |
| JSID | — | number(19) | N | JSID | 系统编号 | ❌ |
| PriCashDividendPS | — | number(18,8) | Y | 原始披露每股股息 (1派X元) | 远端 value_rate=29.8%, 与 `cashdividendps` 冗余 (原始披露版本), 未导出 | ❌ |
| PriSpecialDividendPS | — | number(18,8) | Y | 原始披露每股特别股息 (1派X元) | 远端 value_rate=2.64%, 未导出 | ❌ |
| PriTotalCashDividend | — | number(19,4) | Y | 原始披露派现总额 (元) | 远端 value_rate=30.4%, 未导出 | ❌ |

**HK_Dividend 字段统计**: 官方 71 字段 (含 6 个章节标题占位 + 1 个未命名占位 `公布日期`, 实数据 64 列); 本地导出 32 列 (28 列源自 HK_Dividend + 3 列 `secucode/secuabbr/companycode` 来自 HK_SecuMain JOIN + 1 列 `Statement` 截断). 未导出 36 列 (内部主键 ID / JSID / XGRQ / 派发基准 / 红股 / 转增 / 实物 / 认股证 / 以股代息 / 各种日期细节 / 原始披露冗余三件套等).

## 5. 备注 (聚源原注)

[注1] **InnerCode**: 港股内部编码, 与 `HK_SecuMain.InnerCode` 关联, 得到港股交易代码、简称、公司码等. 本地导出时同时保留 `innercode + secucode + secuabbr + companycode` 四列, 不冗余 JOIN.

[注2] **Process**: 与 `CT_SystemConst.DM` 关联 (`LB=1059 AND DM IN (1001, 3121, 1016, 3131, 3125)`): 1001-预案, 1016-未实施终止, 3121-股东大会通过, 3125-股东大会否决, 3131-方案实施. 本地 SQL 已 `WHERE Process=3131`, 全部 = 3131.

[注3] **AssReportType**: 与 `CT_SystemConst.DM` 关联 (`LB=1987`): 1-中期分配, 2-年度分配, 3-一季度分配, 4-二季度分配, 5-三季度分配, 6-四季度分配, 7-第二次中期分配, 8-特别分配. 本地分布: 2 (年度) 19,058 行 / 1 (中期) 10,784 行 / 8 (特别) 1,097 行 / 5 (Q3) 277 行 / 3 (Q1) 238 行 / 7 (第二次中期) 92 行 / 6 (Q4) 65 行 / 4 (Q2) 43 行.

[注4] **DividendPeriod**: 与 `CT_SystemConst.DM` 关联 (`LB=1314`): 1-1 个月 ... 6-半年度, 12-年度, 90-季度, 99-其他. 本地众数 6 / 12.

[注5] **IfDividend**: 0-否, 1-是. 本地 SQL 已加 `WHERE IfDividend=1`, 全部 = 1.

[注6] **PriDividendUnit**: 原始披露股息单位. 若 = 1100 (港元), 则 `cashdividendpshkd` / `specialdividendpshkd` 是原始派息数据; 否则 `cashdividendps` / `specialdividendps` 是原始数据. 本地未导出, 直接消费港币口径字段即可.

[注7] **DefaultDividendUnit**: 公司预设派发币种, 关联方式同 DividendUnit. 未导出.

[注8] **DividendUnit / TotCashDivUnit**: 与 `CT_SystemConst.DM` 关联 (`LB=1068`), 币种代码表 (节选): 1000-美元, 1100-港元, 1160-日元, 1320-新加坡元, 1420-人民币, 5010-加元, 6010-澳元, 3000-欧元, 3030-英镑, 3031-便士 等. 完整对照表见聚源数据字典.

[注9] **CashDividendPS**: 原始币种每股股息, 多币种派息时优先展示非港元. 配合 `dividendunit` 解读币种. 港币口径请用 `cashdividendpshkd`.

[注10] **OtherOption**: 其他选择方式, 101-以股代息. 未导出.

[注11] **SpecialDividendPS**: 原始币种每股特别股息, 同 [注9].

[注12] **SpecialDividendSubstitute**: 特别股息替代方式, 30-实物分派 / 101-以股代息. 未导出.

[注13] **TotalCashDividend**: 派现总额, 多币种优先非港元, 单币种直接展示. 配合 `totcashdivunit` 解读币种.

[注14] **TotCashDivUnit**: 同 [注8] 币种表. 本地分布: 港元 67.3% / 人民币 24.7% / 美元 4.7%.

[注15] **DividendBase**: 派发基准, 10-已发行股份 / 20-供股新股 / 30-拆细后新股 等. 未导出.

[注16] **PhysicalRefInnerCode**: 实物分派相关公司内码, 与 `HK_SecuMain.InnerCode` 关联. 极少数实物分派场景下使用.

[注17] **更新频率**: 日更新 (`d.XGRQ` 增量游标), 港交所披露后由聚源 T+0/T+1 入库. 一次分红事件一般只记录最新一条数据 (非进度表).

## 6. 主键与唯一性

**业务主键**: 聚源 SQL docstring 标注的逻辑主键为 `(InnerCode, EndDate, AssReportType, DividendPeriod)` — 同一财年可能有多次分配 (中期 + 年度 + 特别 各独立成行).

- 本地实测 31,654 行, 上述四元组重复 **169 行** (~0.5%) — 主要为同一公司同一财年同类型分配的二次发布 / 修订 / 拆分 (如分两批宣派同一财年中期息); 取最新需按 `inserttime` 降序保留首行
- 扩展键 `(innercode, enddate, assreporttype, dividendperiod, dividendpayabledate)` 重复降至 **12 行** (~0.04%) — 业务侧实际唯一性接近 100%
- `(innercode, exdate)` 重复 **219 行** — 同一除净日可能同时除普通息 + 特别息 (两条独立行), **不可作为主键**

**取最新有效行**: 由 SQL 已固定 `Process=3131 AND IfDividend=1`, 本地数据全部为已实施的真实分红事件, 无需再筛阶段; 同主键多行时按 `inserttime` 降序取首.

## 8. 已知限制 / 注意事项

| # | 限制 | 影响 |
|---|---|---|
| 1 | **快照式更新, 非 append-only** | 历史方案可能因港交所更正 / 港股 IPO 历史信息回填而被修改. PIT 消费需用 `initialinfopubldate` (首次公告日, 100% 覆盖) 截断, 不能用 `exdate` (除净日) 作为可知日 |
| 2 | **未来日期存在** | `exdate` 含 2026 年记录, `dividendpayabledate` 最远到 2026-07-24 — 港股公司公告分红实施 + 除净 / 派息日通常提前数月, PIT 截断不当会引入未来信息 |
| 3 | **`cashdividendps` 与 `cashdividendpshkd` 双套字段** | 前者是原始派息币种数据 (单位由 `dividendunit` 决定, 如美元/人民币), 后者统一折算成港元; 一般消费 **港元版本** (`*HKD`) 避免币种问题, 除非需要原始口径 |
| 4 | **特别股息 = 一次性伪高股息陷阱** | `specialdividendpshkd` 占 8.4% 行, 部分港股 (如出售资产、清盘) 会一次性派大额特别股息拉高 LTM 股息率; 计算可持续股息率因子时, **应剔除 `assreporttype=8` (特别分配) 或单独处理 `specialdividendpshkd` 列** |
| 5 | **多币种派息混合** | 本地约 30.5% 行为非港元派息 (人民币 24.7% / 美元 4.7% / 加元 / 日元 等), `cashdividendpshkd` 已统一为港币口径, 但 `totalcashdividend` + `totcashdivunit` 仍是原始币种; 计算公司层派现总额时需按 `totcashdivunit` 折算 |
| 6 | **`dividendtype` 本地 100% 空** | 聚源数据字典未给出 remark, 本地实测全部 None, 字段保留待将来填充, 当前不可消费 |
| 7 | **`lasttradeday` 稀疏 (~3.0% 覆盖)** | 含权交易最后日仅极少数行有值 (远端 value_rate=0.96%), 不应作为主要时点字段; 除净 / 登记 / 派息日均 96% 以上覆盖 |
| 8 | **红股 / 转增 / 实物 / 认购权 / 以股代息系列稀疏 (< 2%)** | 港股以现金分红为主, 非现金分红方式极少 (`sharedividendrate* / transferrat* / scripdividendissueprice` 等), 大部分行这些列为 NaN |
| 9 | **`process` / `ifdividend` 冗余** | 全部 = 3131 / 1 (SQL 已过滤), 因子代码无需消费这两列 |
| 10 | **未导出原始披露三件套** | `PriCashDividendPS` / `PriSpecialDividendPS` / `PriTotalCashDividend` 远端覆盖 29.8% / 2.64% / 30.4%, 是 `*PS / TotalCashDividend` 的原始披露镜像; 若需追溯公告原始数值需扩 SQL |
| 11 | **未导出 7 个分红日期细节** | `DMPublDate / DMSignDate / SMDeciPublDate / TransferBeginDate / TransferEndDate / PayoutDate / ShareDiviListingDate` 等; 主线消费 `initialinfopubldate + exdate + recorddate + dividendpayabledate` 四个关键日足够 |
| 12 | **`secucode` 含前导零** | 港股代码为 5 位字符串 (如 `00001`), pandas 读 parquet 时已保留字符串类型; 与其他源 JOIN 时注意类型一致 (不要 `int(secucode)`) |
| 13 | **同一公司多种类股票独立成行** | 2,474 `secucode` 对应 2,390 `companycode` — 同一公司港股普通股 / 优先股 / 红筹股等独立成 `innercode`; 公司层口径请按 `companycode` 聚合 |

## 9. 数据量速览 (2026-05 实测)

| 指标 | 值 |
|---|---|
| all.parquet 行数 | 31,654 |
| all.parquet 列数 | 32 |
| 文件大小 | ~1.3 MB |
| 唯一 secucode | 2,474 |
| 唯一 companycode | 2,390 |
| 业务主键 (innercode, enddate, assreporttype, dividendperiod) 唯一性 | 31,565 / 31,654 = 99.72% (169 行重复) |
| `initialinfopubldate` 跨度 | 1999-04-09 ~ 2026-04-29 |
| `exdate` 跨度 | 1999-05-17 ~ 2026-05-13 |
| `dividendpayabledate` 最远未来 | 2026-07-24 (已公告未实施事件) |
| `process=3131` (方案实施) | 31,654 (全部) |
| `ifdividend=1` (实际分红) | 31,654 (全部) |
| 含 `specialdividendpshkd` (特别股息) 行 | 2,661 (8.41%) |
| 港币派现 (`totcashdivunit=1100`) | 21,304 (67.3%) |
| 非港元派现 | 9,651 (30.5%) — 人民币 7,818 / 美元 1,487 / 加元 102 / 日元 83 / 其他 |
| 分配类型分布 | 年度 19,058 / 中期 10,784 / 特别 1,097 / Q1-Q4 季度合计 623 / 第二次中期 92 |
| 近年记录密度 | 2025 年 1,537 行, 2024 年 1,527 行, 2023 年 1,436 行 (稳定 ~1,500/年) |

## 10. 使用示例

```python
import pandas as pd

df = pd.read_parquet('.data/raw/gild/hk_eq_stock_dividend/all.parquet')

# 某只港股的分红历史
stock = df[df['secucode'] == '00001']  # 长和
print(stock[['initialinfopubldate', 'exdate', 'assreporttype',
             'cashdividendpshkd', 'specialdividendpshkd']].sort_values('exdate'))

# 计算 LTM 持续股息率口径 (剔除特别股息, 避免伪高股息陷阱)
df_persistent = df[df['assreporttype'] != 8].copy()  # 排除"特别分配"
df_persistent['div_hkd'] = df_persistent['cashdividendpshkd'].fillna(0)  # 仅普通现金股息

# 港币口径的派现总额 (单股层面, 公司层需按 companycode 聚合)
df['yr'] = df['exdate'].dt.year
annual = df.groupby(['secucode', 'yr'])['cashdividendpshkd'].sum().reset_index()

# 识别 "伪高股息" — 当年特别股息 > 当年普通股息 2 倍以上的事件
yearly = df.groupby(['secucode', 'yr']).agg(
    cash=('cashdividendpshkd', 'sum'),
    special=('specialdividendpshkd', 'sum')
).reset_index()
yearly['trap'] = (yearly['special'] > 2 * yearly['cash']) & (yearly['special'] > 0)
print(yearly[yearly['trap']].head(20))

# 公司层 (合并多类股票, 同 companycode 不同 secucode 视为同一发行人)
company_div = df.groupby(['companycode', df['exdate'].dt.year])['cashdividendpshkd'].sum()
```

> **PIT 使用警告**: matrix / 因子代码消费本表时, 必须用 `initialinfopubldate` (首次公告日, 100% 覆盖) 截断, 而非 `exdate` (除净日) — 公告早于除净日数周到数月, 公告日才是市场可知信息; 否则会引入除净日窗口的未来信息.

## 11. 上下游 / 维护

| 项 | 入口 |
|---|---|
| 拉取 (主表) | `agent/plugins/auto-data/skills/gild/scripts/gild_export.py --keys hk_stock_dividend` |
| 导入本地 | `gild_import.py` (since_col=`d.XGRQ` 增量, 全量 = snapshot 覆盖) |
| matrix 派生 | (按需) 通过 `quant_core.data.adapter.raw_to_matrix.convert` 派生为以 (secucode × exdate) 为索引的 OTV matrix, 用于港股复权 / 股息率因子计算 |
| 上游 raw | (无, 直接来自聚源 Oracle) |
| 下游 cache | 由消费方按需缓存到 `.data/cache/factor/<style>/<name>/` |
| 字段索引登记 | `.data/raw/gild/FIELD_INDEX.md` (维护中, 本表待加入清单) |
| 关联表 | `hk_eq_stock_basicinfo` (港股基础信息, 含 `secucode/innercode/companycode` 主键) / `hk_eq_stock_adj_factor` (港股复权因子, 与本表 `exdate` 联用做反查口径) / `hk_eq_stock_quote_1d` (港股日行情, 与本表 `cashdividendpshkd` 联用算股息率) / `hk_eq_stock_fininfo` (港股财报, 与本表 `enddate` 联用做财年对齐) |

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是事件/区间型数据。转日频 matrix 时必须按业务生效日做 merge-asof 或区间展开，并保留显式退出/失效状态；禁止用普通 reindex().ffill() 改变事件语义。
