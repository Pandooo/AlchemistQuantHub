---
matrix_schema:
  ann_date_col: trading_day
  biz_date_col: trading_day
  symbol_col: bond_code
  form: OTV
  field_roles:
    ann_date: trading_day
    biz_date: trading_day
    symbol: bond_code
---

# cn_bond_ib_deriv_1d — 银行间债券日度衍生行情

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

银行间债券市场全品种日度衍生行情: 全价收盘/加权价 + YTM + 久期/修正久期/凸性/DV01 + 利率久期/利差久期。不含可转债/ABS/永续债。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | `Bond_Deriv` (table_id=2436) + `Bond_Code` (table_id=802) |
| 导出脚本 | gild_export.py (key=bond_ib_deriv_1d) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 银行间债券市场 (SecuMarket=89), 含国债/政金债/地方债/短融/中票/企业债/同业存单等 |
| 时间 | 本地仅 2026 + incr (历史 1990-2025 待回填), 按年分区 |
| 频率 | 日频 (交易日) |

## 3. 数据组织形式

**OTTV** — 债券 × 交易日 × 类型 (收盘CL/加权WAP) × 多衍生指标。当前仅导出 CL + WAP 两套核心 16 字段, 官方原表 70 列覆盖开/高/低/收/加权 5 套。

## 4. 主键与唯一性

业务主键: `(bond_code, trading_day)` — 银行间代码在 SecuMarket=89 内唯一。

## 5. 注意事项

1. 仅银行间 (SecuMarket=89), 交易所债券衍生指标需另建单元
2. 银行间无净价行情字段, 净价 = `close_dirty_price - accrued_interest` 自行计算
3. `ir_duration_cl`/`spread_duration_cl` 覆盖率仅 ~0.55%, 不应作通用字段
4. 违约债衍生指标计算至实际违约日前一天, 之后全 NULL
5. 历史 1990-2025 未回填, 长期回测需先全量回灌
6. 流动性差品种 (部分 NCD/城投) 的 `ytm_cl` 可能为 NULL

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 2026 年行数 | 4,014,659 |
| 列数 | 16 |
| 估算全量 | 3000-6000 万行 / 3-8 GB |

## 字段定义

### A. 本地导出字段映射 (16 列)

| 列名 (本地) | 列名 (官方) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `bond_code` | `Bond_Code.SecuCode` | varchar2(10) | True | 债券代码 | 银行间交易代码 (6~9 位数字, 如 "240215"/"101564021"); 来自 `Bond_Code` JOIN | ✓ |
| `bond_abbr` | `Bond_Code.SecuAbbr` | varchar2(100) | True | 债券简称 | 例: "24国开15"、"15华能集MTN002" | ✓ |
| `trading_day` | `Bond_Deriv.TradingDay` | date | False | 交易日期 | — | ✓ |
| `accrued_interest` | `Bond_Deriv.AccruedInterest` | number(18,12) | True | 每百元应计利息(元) | 净价 = 全价 − 应计利息 (银行间无净价行情字段) | ✓ |
| `years_to_maturity` | `Bond_Deriv.YearsToMaturity` | number(19,4) | True | 待偿期(年) | — | ✓ |
| `close_dirty_price` | `Bond_Deriv.CloseDirtyPrice` | number(19,4) | True | 全价收盘价(元) | 面值 100, 银行间以全价成交 | ✓ |
| `ytm_cl` | `Bond_Deriv.YTM_CL` | number(18,10) | True | 收盘价到期收益率(%) | 流动性差的品种 (部分 NCD/城投) 可能 NULL | ✓ |
| `duration_cl` | `Bond_Deriv.Duration_CL` | number(18,10) | True | 收盘价麦氏久期 | — | ✓ |
| `modified_duration_cl` | `Bond_Deriv.ModifiedDuration_CL` | number(18,10) | True | 收盘价修正久期 | — | ✓ |
| `convexity_cl` | `Bond_Deriv.Convexity_CL` | number(18,10) | True | 收盘价凸性 | — | ✓ |
| `ir_duration_cl` | `Bond_Deriv.IRDuration_CL` | number(18,10) | True | 收盘价利率久期 | 官方 value_rate ≈ 0.55% (覆盖率低, 本地多数 NaN) | ✓ |
| `spread_duration_cl` | `Bond_Deriv.SpreadDuration_CL` | number(18,10) | True | 收盘价利差久期 | 官方 value_rate ≈ 0.55% (覆盖率低) | ✓ |
| `basis_point_value_cl` | `Bond_Deriv.BasisPointValue_CL` | number(18,10) | True | 收盘价基点价值 (DV01) | — | ✓ |
| `weighted_dirty_price` | `Bond_Deriv.WeightedDirtyPrice` | number(19,4) | True | 全价加权价(元) | 成交量加权, 反映当日实际成交价格 | ✓ |
| `ytm_wap` | `Bond_Deriv.YTM_WAP` | number(18,10) | True | 加权价到期收益率(%) | — | ✓ |
| `modified_duration_wap` | `Bond_Deriv.ModifiedDuration_WAP` | number(18,10) | True | 加权价修正久期 | — | ✓ |

### B. 官方 `Bond_Deriv` 完整字段 (tid=2436, 70 列, 按官方分组)

> 下表用于核对当前 SQL 仅导出 16 列 的取舍。其余 5 套指标 (开/高/低 全价相关) 和 IR/Spread Convexity、PointSpreadYield 系列均未导出, 如需可扩 SQL。

#### B.1 基础字段 (order 1-7)

| 列名 (官方) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|
| `ID` | number(19) | False | ID | 行号主键 | ✗ |
| `InnerCode` | number(10) | False | 内部编码 | [注1] 与 `Bond_Code.InnerCode` 关联得交易代码、简称等 | ✗ (JOIN 后落 `bond_code`/`bond_abbr`) |
| `TradingDay` | date | False | 交易日期 | — | ✓ → `trading_day` |
| `SecuMarket` | number(10) | False | 证券市场 | [注2] 与 `CT_SystemConst` 关联: 12-上交所固收, 18-深交所综合收益, 21-上交所大宗, 81-三板, 83-上交所, 89-银行间, 90-深交所 — 本单元固定 89 | ✗ (WHERE 过滤) |
| `AccruedDays` | number(10) | True | 计息天数 | — | ✗ |
| `AccruedInterest` | number(18,12) | True | 每百元应计利息(元) | — | ✓ |
| `YearsToMaturity` | number(19,4) | True | 待偿期(年) | — | ✓ |

#### B.2 开盘价相关指标 (order 8-19, 全部未导出)

| 列名 (官方) | 类型 | 中文名 | 是否导出 |
|---|---|---|---|
| `OpenDirtyPrice` | number(19,4) | 全价开盘价(元) | ✗ |
| `YTM_OP` | number(18,10) | 开盘价到期收益率(%) | ✗ |
| `Duration_OP` | number(18,10) | 开盘价麦氏久期 | ✗ |
| `ModifiedDuration_OP` | number(18,10) | 开盘价修正久期 | ✗ |
| `Convexity_OP` | number(18,10) | 开盘价凸性 | ✗ |
| `IRDuration_OP` | number(18,10) | 开盘价利率久期 | ✗ |
| `SpreadDuration_OP` | number(18,10) | 开盘价利差久期 | ✗ |
| `IRConvexity_OP` | number(18,10) | 开盘价利率凸性 | ✗ |
| `SpreadConvexity_OP` | number(18,10) | 开盘价利差凸性 | ✗ |
| `PointSpreadYield_OP` | number(18,10) | 开盘价点差收益率(%) | ✗ |
| `BasisPointValue_OP` | number(18,10) | 开盘价基点价值 | ✗ |

#### B.3 最高价相关指标 (order 20-31, 全部未导出)

| 列名 (官方) | 类型 | 中文名 | 是否导出 |
|---|---|---|---|
| `HighDirtyPrice` | number(19,4) | 全价最高价(元) | ✗ |
| `YTM_HI` | number(18,10) | 最高价到期收益率(%) | ✗ |
| `Duration_HI` | number(18,10) | 最高价麦氏久期 | ✗ |
| `ModifiedDuration_HI` | number(18,10) | 最高价修正久期 | ✗ |
| `Convexity_HI` | number(18,10) | 最高价凸性 | ✗ |
| `IRDuration_HI` | number(18,10) | 最高价利率久期 | ✗ |
| `SpreadDuration_HI` | number(18,10) | 最高价利差久期 | ✗ |
| `IRConvexity_HI` | number(18,10) | 最高价利率凸性 | ✗ |
| `SpreadConvexity_HI` | number(18,10) | 最高价利差凸性 | ✗ |
| `PointSpreadYield_HI` | number(18,10) | 最高价点差收益率(%) | ✗ |
| `BasisPointValue_HI` | number(18,10) | 最高价基点价值 | ✗ |

#### B.4 最低价相关指标 (order 32-43, 全部未导出)

| 列名 (官方) | 类型 | 中文名 | 是否导出 |
|---|---|---|---|
| `LowDirtyPrice` | number(19,4) | 全价最低价(元) | ✗ |
| `YTM_LO` | number(18,10) | 最低价到期收益率(%) | ✗ |
| `Duration_LO` | number(18,10) | 最低价麦氏久期 | ✗ |
| `ModifiedDuration_LO` | number(18,10) | 最低价修正久期 | ✗ |
| `Convexity_LO` | number(18,10) | 最低价凸性 | ✗ |
| `IRDuration_LO` | number(18,10) | 最低价利率久期 | ✗ |
| `SpreadDuration_LO` | number(18,10) | 最低价利差久期 | ✗ |
| `IRConvexity_LO` | number(18,10) | 最低价利率凸性 | ✗ |
| `SpreadConvexity_LO` | number(18,10) | 最低价利差凸性 | ✗ |
| `PointSpreadYield_LO` | number(18,10) | 最低价点差收益率(%) | ✗ |
| `BasisPointValue_LO` | number(18,10) | 最低价基点价值 | ✗ |

#### B.5 收盘价相关指标 (order 44-55)

| 列名 (官方) | 类型 | 中文名 | 是否导出 |
|---|---|---|---|
| `CloseDirtyPrice` | number(19,4) | 全价收盘价(元) | ✓ → `close_dirty_price` |
| `YTM_CL` | number(18,10) | 收盘价到期收益率(%) | ✓ → `ytm_cl` |
| `Duration_CL` | number(18,10) | 收盘价麦氏久期 | ✓ → `duration_cl` |
| `ModifiedDuration_CL` | number(18,10) | 收盘价修正久期 | ✓ → `modified_duration_cl` |
| `Convexity_CL` | number(18,10) | 收盘价凸性 | ✓ → `convexity_cl` |
| `IRDuration_CL` | number(18,10) | 收盘价利率久期 | ✓ → `ir_duration_cl` |
| `SpreadDuration_CL` | number(18,10) | 收盘价利差久期 | ✓ → `spread_duration_cl` |
| `IRConvexity_CL` | number(18,10) | 收盘价利率凸性 | ✗ |
| `SpreadConvexity_CL` | number(18,10) | 收盘价利差凸性 | ✗ |
| `PointSpreadYield_CL` | number(18,10) | 收盘价点差收益率(%) | ✗ |
| `BasisPointValue_CL` | number(18,10) | 收盘价基点价值 (DV01) | ✓ → `basis_point_value_cl` |

#### B.6 加权价相关指标 (order 56-67)

| 列名 (官方) | 类型 | 中文名 | 是否导出 |
|---|---|---|---|
| `WeightedDirtyPrice` | number(19,4) | 全价加权价(元) | ✓ → `weighted_dirty_price` |
| `YTM_WAP` | number(18,10) | 加权价到期收益率(%) | ✓ → `ytm_wap` |
| `Duration_WAP` | number(18,10) | 加权价麦氏久期 | ✗ |
| `ModifiedDuration_WAP` | number(18,10) | 加权价修正久期 | ✓ → `modified_duration_wap` |
| `Convexity_WAP` | number(18,10) | 加权价凸性 | ✗ |
| `IRDuration_WAP` | number(18,10) | 加权价利率久期 | ✗ |
| `SpreadDuration_WAP` | number(18,10) | 加权价利差久期 | ✗ |
| `IRConvexity_WAP` | number(18,10) | 加权价利率凸性 | ✗ |
| `SpreadConvexity_WAP` | number(18,10) | 加权价利差凸性 | ✗ |
| `PointSpreadYield_WAP` | number(18,10) | 加权价点差收益率(%) | ✗ |
| `BasisPointValue_WAP` | number(18,10) | 加权价基点价值 | ✗ |

#### B.7 元字段 (order 68-70)

| 列名 (官方) | 类型 | 中文名 | 是否导出 |
|---|---|---|---|
| `InsertTime` | date | 发布时间 | ✗ |
| `UpdateTime` | date | 更新时间 | ✗ |
| `JSID` | number(19) | JSID | ✗ |

### C. 维表 `Bond_Code` 完整字段 (tid=802, 37 列)

> 本单元仅 JOIN 取出 `SecuCode` (→ `bond_code`) 与 `SecuAbbr` (→ `bond_abbr`), 其余 35 列均未导出。建模需要发行人/分类/到期日等属性时, 应另建静态字典单元或在 SQL 扩展。

| 列名 | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|
| `ID` | number(19) | False | ID | — | ✗ |
| `MainCode` | number(10) | False | 统一内部编码 | [注1] 与发行的债券对应, 不随交易市场改变 | ✗ |
| `InnerCode` | number(10) | False | 债券内部编码 | [注2] 同一债券跨市场会有多个 InnerCode, 一个市场对应一个 | ✗ (JOIN key) |
| `CompanyCode` | number(10) | True | 公司代码(发债公司内部编码) | [注3] ABS 展示原始权益人/发起机构总代码, 其他展示发债人公司代码 | ✗ |
| `SecuCode` | varchar2(10) | True | 债券代码 | — | ✓ → `bond_code` |
| `SecuAbbr` | varchar2(100) | True | 债券简称 | — | ✓ → `bond_abbr` |
| `ChiSpelling` | varchar2(50) | True | 拼音债券简称 | — | ✗ |
| `ExtendedAbbr` | varchar2(100) | True | 扩位简称 | value_rate ≈ 2.76% | ✗ |
| `ExtendedSpelling` | varchar2(50) | True | 拼音扩位简称 | value_rate ≈ 2.76% | ✗ |
| `ChiName` | varchar2(200) | True | 债券全称 | — | ✗ |
| `ChiNameAbbr` | varchar2(100) | True | 中文名称缩写 | value_rate ≈ 29.22% | ✗ |
| `EngName` | varchar2(200) | True | 英文名称 | — | ✗ |
| `EngNameAbbr` | varchar2(50) | True | 英文名称缩写 | value_rate ≈ 1.54% | ✗ |
| `IssueYear` | number(10) | True | 债券年度 | — | ✗ |
| `IssuePhase` | number(10) | True | 债券期次 | — | ✗ |
| `Currency` | number(10) | True | 计量货币 | [注4] LB=1068: 1000-美元, 1420-人民币元, 3000-欧元, 9990-SDR | ✗ |
| `SecuMarket` | number(10) | True | 证券市场 | [注5] LB=201: 16-上海票据交易所, 18-北交所, 71-柜台, 73-一级市场, 81-三板, 83-上交所, 84-其他, 89-银行间, 90-深交所, 310-机构间私募 — 本单元 WHERE = 89 | ✗ (WHERE 过滤) |
| `ListedDate` | date | True | 上市日期 | value_rate ≈ 97.34% | ✗ |
| `ListedSector` | number(10) | True | 上市板块 | [注6] LB=207: 1-主板, 2-中小企业板, 3-三板, 4-其他, 5-大宗交易, 6-创业板, 7-科创板, 8-北交所股票, 101/102/103-NASDAQ-GS/GM/CM, 201-240-伦交所各板 | ✗ |
| `ListedState` | number(10) | True | 上市状态 | [注7] LB=1176: 1-上市, 3-暂停, 5-终止, 9-其他 | ✗ |
| `DelistDate` | date | True | 摘牌日 | — | ✗ |
| `Issuer` | varchar2(200) | True | 发行人 | — | ✗ |
| `IssuerNature` | number(10) | True | 发行人性质 | [注8] LB=1414 (排除 21): 10-央行, 11-政策性银行, 13-商业银行, 20-财政部, 22-地方财政, 29-其他部委, 31-证券公司, 33-信托, 35-保险, 39-其他非银金, 70-国际机构, 75-自然人, 80-外国主权政府, 81-外国地方政府, 91-建设基金, 99-一般企业, 100-地方融资平台 | ✗ |
| `IssuerCode` | number(10) | True | 发行人代码 | [注9] ABS 展示原始权益人/发起机构代码, 同 OriginatorCode 和 CreatOrgCode; 其他类型展示发债人 | ✗ |
| `GuarantorCode` | number(10) | True | 担保人代码 | — | ✗ |
| `CreatOrgCode` | number(10) | True | 发起机构代码 | — | ✗ |
| `OriginatorCode` | number(10) | True | 原始权益人代码 | — | ✗ |
| `ManagerCode` | number(10) | True | 受托机构/计划管理人代码 | — | ✗ |
| `CustodyCode` | number(10) | True | 托管银行代码 | — | ✗ |
| `InterestEndDate` | date | True | 到期日 | [注10] 依次取实际到期日/债券截止日; 可转债依次取停止转股日/实际到期日/期限截止日 | ✗ |
| `BondNature` | number(10) | True | 债券类别 | [注11] LB=1243: 1-企业债, 2-金融债, 3-金融次级债, 4-国债现货, 5-央行票据, 6-短融, 7-MBS, 8-ABS, 9-混合资本债, 10-可转债, 11-国库现金管理, 12-资产证券化, 13-公司债, 14-中票, 15-转债分离公司债, 16-地方政府债, 17-中小企业集合票据, 18-集合债, 19-超短融, 20-PPN, 21-次级定期债务, 22-中小企业区域集优票据, 23-政府支持债, 24-中小企业私募债, 25-资产支持票据, 26-小微扶持债, 27-二级资本债, 28-中小企业可交换私募债, 29-可交换公司债, 30-同业存单, 31-区域集优中票, 32-项目收益票据, 33-项目收益债, 34-证券公司短期公司债, 35-保险公司资本补充债, 36-非公开公司债, 37-CRMW, 38-CLN, 39-其他一级资本工具, 40-标准化票据, 41-自贸区债, 42-TLAC 非资本债, 99-其他 | ✗ |
| `BondTypeLevel1` | number(10) | True | 债券分类(级别1) | [注12] 1000-国债, 1100-央票, 1200-政策性银行债, 1300-商业银行债, 1400-证券公司债, 1500-其他金融机构债, 1600-企业债, 1700-公司债, 1800-中票, 1900-短融, 2000-ABS, 2100-国际机构债, 2200-可转债, 2300-分离交易可转债, 2400-地方政府债, 2500-中小集合票据, 2600-集合债, 2700-次级债, 2800-中小私募债, 2900-PPN, 3000-中小可交换私募债, 3100-小微扶持债, 3200-项目收益票据, 3300-项目收益债, 3400-券商短融, 3500-可交换公司债, 3600-保险资本补充债, 3700-非公开公司债, 3800-CRMW, 3900-CLN, 9900-其他 | ✗ |
| `BondTypeLevel1Desc` | varchar2(50) | True | 债券分类说明(级别1) | — | ✗ |
| `BondTypeLevel2` | number(10) | True | 债券分类(级别2) | [注13] 细分常量, 如 1001-记帐式国债, 1003-储蓄国债, 1201-国开, 1202-进出口, 1203-农发, 1301-商业银行普通债, 1303-商业银行次级债, 1902-券商短融, 1903-超短融, 2001-MBS, 2004-资产支持票据, 2005-车贷 ABS, 2006-信贷 ABS 等 (完整见聚源字典) | ✗ |
| `BondTypeLevel2Desc` | varchar2(50) | True | 债券分类说明(级别2) | — | ✗ |
| `UpdateTime` | date | False | 更新时间 | — | ✗ |
| `JSID` | number(19) | False | JSID | — | ✗ |

## 备注汇总

### `Bond_Deriv` 注 (2 条)

- **[注1] InnerCode → Bond_Code**: 与 `Bond_Code.InnerCode` 关联, 取得债券的交易代码、债券简称等。本单元已通过 SQL JOIN 完成此关联, 落地为 `bond_code`/`bond_abbr` 字段。
- **[注2] SecuMarket 代码集**: `(LB = 201 AND DM IN (81,83,89,90)) OR (LB = 1006 AND DM IN (12,18,21))` → 12-上交所固定收益平台, 18-深交所综合收益平台, 21-上交所大宗交易, 81-三板, 83-上交所, 89-银行间, 90-深交所。本单元固定 89 (银行间)。

### `Bond_Code` 注 (13 条, 简要)

- [注1] MainCode 与发行债券对应, 跨市场不变。
- [注2] InnerCode 跨市场会产生多个, 一个市场对应一个。
- [注3] ABS 的 CompanyCode 展示原始权益人/发起机构总代码, 其他展示发债人代码。
- [注4] Currency: LB=1068, DM in (1000-USD, 1420-CNY, 3000-EUR, 9990-SDR)。
- [注5] SecuMarket: LB=201, 已在 Bond_Deriv 注2 列出 (Bond_Code 的代码集略宽, 含 16/18/71/73/84/310)。
- [注6] ListedSector: LB=207, 8 种 A 股板块 + NASDAQ/伦交所各板。
- [注7] ListedState: LB=1176, 1-上市/3-暂停/5-终止/9-其他。
- [注8] IssuerNature: LB=1414 (除 21), 17 类发行人。
- [注9] IssuerCode: ABS 展示原始权益人/发起机构, 其他展示发债人 (= CompanyCode)。
- [注10] InterestEndDate 取值顺序: 实际到期日 → 债券截止日; 可转债: 停止转股日 → 实际到期日 → 期限截止日。
- [注11] BondNature: LB=1243, 42+ 种债券类别细码。
- [注12] BondTypeLevel1: 32 种粗分类。
- [注13] BondTypeLevel2: 60+ 种细分类。
