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

# cn_eq_stock_sharestru — A 股股本结构变动

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

A 股上市公司每次股本变动事件对应的总股本 / 各分量股本快照 (总股本 / A股 / B股 / H股 / 限售股 / 各类股东持股分量), 事件型非固定频率. 来源聚源 LC_ShareStru, snapshot 全量覆盖.

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | LC_ShareStru (table_id=302, 公司股本结构变动) |
| 导出脚本 | gild_export.py (key=share_stru, type=snapshot) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 沪深 A 股 (SecuCategory=1, SecuMarket IN 83/90), 科创板严重不足 (仅 36 行/1 只 688287) |
| 时间 | 1987-03-12 至今 (pre-1990 为追溯性披露), 常规消费窗口 2005+ |
| 频率 | 事件型 (不定频, 随股本变动事件触发) |

## 3. 数据组织形式

OTV (Object x Time x Value), 事件型 — Object=secucode, Time=enddate (股本变动截止日), Value=股本结构全量快照. 非固定频率, 同一股票一年可能 0~30+ 次变动. Snapshot 全量覆盖.

## 4. 目录结构

    cn_eq_stock_sharestru/
    ├── all.parquet          # 全量快照 (283,867 行, 44 列, 11.83 MB)
    ├── incr.parquet         # 增量缓存 (6,890 行)
    └── README.md

## 5. 主键与唯一性

业务主键: `(secucode, exchange, enddate, changetype)`

全表 283,867 行去重后 283,718 (重复 149 行), 主要为早期同主键多次披露. 消费前必去重, 推荐保留最新 infopubldate.

## 6. 注意事项

1. 事件型不定频, 非日度切片 — 消费前必须 ffill 或按 PIT 切片
2. changetype 50% NULL — 早期增量补录/追溯更新行可能无变动原因标记
3. 计算 vs 披露双口径并存 — RestrictedAShares/NonResiSharesJY 是聚源计算值, RestrictAShareP/NonRestrictedShares 是公司披露值, 引用时须明确口径
4. 股改前后字段不可混用 — 2005 前用 FloatShare/AFloatListed 等老格式, 股改后用 RestrictedShares + 5 大类持股
5. 科创板覆盖严重不足 (仅 1 只/36 行), 补拉链路可能中断, 使用前需重跑
6. X 开头预登记代码 1,352 只 / 9,962 行, 非真实交易代码, 消费前应过滤 `secucode.str.match(r'^\d{6}$')`
7. GDR / 优先股 / B 股 / H 股相关字段几乎全 NULL (>97%)
8. infopubldate 偶有早于 enddate (预披露场景), PIT 时取两者 max 更稳妥

## 7. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 283,867 |
| 列数 | 44 |
| 文件大小 | 11.83 MB (all.parquet) |
| 唯一 secucode | 6,283 (含 1,352 X 前缀预登记代码) |
| 交易所分布 | SH 108,610 / SZ 175,257 |
| incr.parquet | 6,890 行 |

## 3. 字段表 (本地 vs 官方)

> 列顺序按本地 parquet, 备注引用 §10 [注 N]. 官方 `LC_ShareStru` 共 80 列 (含 3 个分组标题行 + 77 个数据列), 本地落盘 44 列 (40 列来自 LC_ShareStru + 3 列派生自 SecuMain (SecuCode/SecuAbbr/exchange CASE) + 1 列派生自 CT_SystemConst.MS LB=1022).

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `SecuMain.SecuCode` | `secucode` | str (varchar2(10)) | TRUE | 证券代码 | JOIN SecuMain, 仅留 SecuCategory=1 (A股) + SecuMarket∈(83,90); 含 X 开头的预登记内部代码 (历史样本, 见 §9) | YES |
| `SecuMain.SecuAbbr` | `secuabbr` | str | TRUE | 证券简称 | 来自 SecuMain, 历史曾用名以最近一次为准 | YES |
| `SecuMain.SecuMarket` (decoded) | `exchange` | str | TRUE | 交易所 | 83→SH / 90→SZ; 本地 CASE 翻译 | YES |
| `EndDate` | `enddate` | datetime64[us] | FALSE | 截止日期 | 股本变动业务时间, PK 组成; 同日多事件由 changetype 区分 | YES |
| `InfoPublDate` | `infopubldate` | datetime64[us] | TRUE | 信息发布日期 | 披露日, PIT 切片必用 (与 enddate 间隔中位 49 日, 最大可达 6 年; 偶有早于 enddate 的预披露, 见 §9) | YES |
| `PerValue` | `pervalue` | float64 (number(25,10)) | TRUE | 每股面值 (元) | 全表 NULL 率 0.07%, 绝大多数为 1.0 (人民币 1 元/股) | YES |
| `TotalShares` | `totalshares` | int64 (number(16,0)) | TRUE | 总股本 (股) | 全表 NULL 率 0%; 总股本 ≈ ashares + bsharestotal + hshares + otherfloatshares | YES |
| `Ashares` | `ashares` | float64 (number(16,0)) | TRUE | 1.A股(股) | 全表 NULL 率 0%; 包含 afloats + nonlistedshares | YES |
| `AFloats` | `afloats` | float64 (number(16,0)) | TRUE | 1)流通A股(股) | A 股中已上市可流通部分; 全表 NULL 率 9.18% | YES |
| `RestrictedAShares` | `restrictedashares` | float64 (number(16,0)) | TRUE | 1.1)有限售条件的流通A股(股)(计算) | [注 1] 聚源按股权登记日 + 高管股锁定**计算**值, 与 restrictasharep 披露值口径不同; NULL 率 31.96% | YES |
| `NonResiSharesJY` | `nonresisharesjy` | float64 (number(16,0)) | TRUE | 1.2)无限售条件流通A股(股)(计算) | [注 1] 聚源**计算**值; NULL 率 9.18% | YES |
| `RestrictAShareP` | `restrictasharep` | float64 (number(16,0)) | TRUE | 1.3)有限售条件的流通A股(股)(披露) | [注 1] 公司公告原始**披露**值; NULL 率 28.87% | YES |
| `NonRestrictedShares` | `nonrestrictedshares` | float64 (number(16,0)) | TRUE | 1.4)无限售条件流通A股(股)(披露) | [注 1] 公司公告原始**披露**值; NULL 率 20.52%; 列名虽叫 "NonRestrictedShares" 但语义局限于 A 股 (非全口径无限售合计) | YES |
| `NonListedShares` | `nonlistedshares` | float64 (number(16,0)) | TRUE | 2)未流通A股(股) | A 股中尚未上市流通部分 (老股本/IPO 前); NULL 率 79.51% (现代公司绝大多数已全流通) | YES |
| `BsharesTotal` | `bsharestotal` | float64 (number(16,0)) | TRUE | 2.B股(股) | B 股总数 (新口径, 含已流通 + 未流通 B 股); NULL 率 97.30% (大多数 A 股无 B 股) | YES |
| `ListedBShares` | `listedbshares` | float64 (number(16,0)) | TRUE | 1)流通B股(股) | NULL 率 97.31% | YES |
| `NonResiBShares` | `nonresibshares` | float64 (number(16,0)) | TRUE | 其中:无限售流通B股 | NULL 率 97.31% | YES |
| `Hshares` | `hshares` | float64 (number(16,0)) | TRUE | 3.H股(股) | A+H 股公司的 H 股部分; NULL 率 97.22% | YES |
| `RestrictedHShares` | `restrictedhshares` | float64 (number(16,0)) | TRUE | 有限售H股 | NULL 率 99.94% | YES |
| `NonRestrictedHShares` | `nonrestrictedhshares` | float64 (number(16,0)) | TRUE | 无限售H股 | NULL 率 97.22% | YES |
| `OtherFloatShares` | `otherfloatshares` | float64 (number(16,0)) | TRUE | 4.海外上市股(股) | 含 S/N/D 股 (新加坡 / 纽约 / 德国 上市), 本地未单独拆 Sshares/Nshares/Dshares; NULL 率 99.95% | YES |
| `RestrictedShares` | `restrictedshares` | float64 (number(16,0)) | TRUE | 有限售条件的流通股(股) | 股改后披露格式: 有限售流通股合计; NULL 率 33.59% | YES |
| `StateHolding` | `stateholding` | float64 (number(16,0)) | TRUE | A.国家持股(股) | 有限售流通股 - 国家持股分量; NULL 率 97.66% | YES |
| `SLegalPersonHolding` | `slegalpersonholding` | float64 (number(16,0)) | TRUE | B.国有法人持股(股) | 有限售 - 国有法人; NULL 率 86.07% | YES |
| `OtherDCapitalHolding` | `otherdcapitalholding` | float64 (number(16,0)) | TRUE | C.其他内资持股(股) | 有限售 - 其他内资合计 (≈ dlegalperson + dnaturalperson + ...); NULL 率 38.03% | YES |
| `DLegalPersonHolding` | `dlegalpersonholding` | float64 (number(16,0)) | TRUE | a.境内法人持股(股) | 其他内资 - 境内法人细分; NULL 率 69.75% | YES |
| `DNaturalPersonHolding` | `dnaturalpersonholding` | float64 (number(16,0)) | TRUE | b.境内自然人持股(股) | 其他内资 - 境内自然人细分; NULL 率 45.36% | YES |
| `ManagementShares` | `managementshares` | float64 (number(16,0)) | TRUE | ##高管股(股) | 高管持股 (锁定股 / 高管限售部分, 单独标记); NULL 率 61.78% | YES |
| `ForeignHolding` | `foreignholding` | float64 (number(16,0)) | TRUE | D.外资持股(股) | 有限售 - 外资合计 (≈ flegalperson + fnaturalperson); NULL 率 92.77% | YES |
| `FLegalPersonHolding` | `flegalpersonholding` | float64 (number(16,0)) | TRUE | 其中:境外法人持股(股) | 外资 - 境外法人; NULL 率 95.94% | YES |
| `FNaturalPersonHolding` | `fnaturalpersonholding` | float64 (number(16,0)) | TRUE | 其中:境外自然人持股(股) | 外资 - 境外自然人; NULL 率 96.23% | YES |
| `FloatShare` | `floatshare` | float64 (number(16,0)) | TRUE | 流通股份(股) | **股改前**披露格式的流通股合计, 与 afloats 不同 (afloats 是股改后口径); NULL 率 7.50% | YES |
| `AFloatListed` | `afloatlisted` | float64 (number(16,0)) | TRUE | 1)已上市流通A股(包含高管股)(股) | 股改前格式 - 已上市流通 A 股; NULL 率 9.18% | YES |
| `StategicInvestorShares` | `stategicinvestorshares` | float64 (number(16,0)) | TRUE | 2)战略投资者配售持股(股) | 股改前格式 - 战略投资者配售; NULL 率 99.83% | YES |
| `CommonLPShares` | `commonlpshares` | float64 (number(16,0)) | TRUE | 3)一般法人配售持股(股) | 股改前格式; NULL 率 98.32% | YES |
| `MutualFundShares` | `mutualfundshares` | float64 (number(16,0)) | TRUE | 4)基金配售持股(股) | 股改前格式; NULL 率 99.95% | YES |
| `RestrictedAFloatShares` | `restrictedafloatshares` | float64 (number(16,0)) | TRUE | 8)有限售流通A股(股) | 股改前格式 - 有限售流通 A 股; NULL 率 47.23% | YES |
| `ForeignHoldingAshares` | `foreignholdingashares` | float64 (number(16,0)) | TRUE | 外资持A股(股) | QFII/RQFII/陆股通等持有 A 股口径; NULL 率 92.82% | YES |
| `ChangeType` | `changetype` | float64 (number(10)) | TRUE | 股本变动原因类别 | [注 2] LB=1022, 详见 §10 注 2 完整 89 项枚举 (官方); 本地观测 64 个值; 50.02% NULL 表示该行无变动事件标记 (历史增量补录) | YES |
| `CT_SystemConst.MS` (LB=1022) | `change_type_name` | str | TRUE | 股本变动原因类别名称 | LEFT JOIN 派生; top: 48=可转换债券转股 (16,446) / 130=高管股份减少 (16,162) / 137=高管股份增加 (15,513) / 84=股权激励方案实施 / 8=送转股 / 35=股份回购 | YES |
| `ChangeReason` | `changereason` | str (varchar2(255)) | TRUE | 股本变动原因说明 | 公司公告原始文字说明 (如 "10配3; 16.4627万股优先股转为普通股148.1643万股"); NULL 率 50.03% | YES |
| `GDRshares` | `gdrshares` | object (number(16,0)) | TRUE | 5.GDR代表基础股票(股) | 全球存托凭证基础股票; 全表几乎全 NULL (100.00%), 仅少量 GDR 公司 (如华泰证券) 有值 | YES |
| `PreferredAndOtherShares` | `preferredandothershares` | object (number(16,0)) | TRUE | 6.优先股及其他(股) | 优先股及其他特殊股份合计; 全表几乎全 NULL (100.00%) | YES |
| `PreferredShares` | `preferredshares` | object (number(16,0)) | TRUE | 其中:优先股(股) | 优先股 (仅少量公司发行, 如工行 / 农行); 全表几乎全 NULL (100.00%) | YES |
| `ID` | — | number(19) | FALSE | ID | 主键 ID, 业务无用 | NO |
| `CompanyCode` | — | number(10) | FALSE | 公司代码 | [注 3] JOIN SecuMain, 转 SecuCode 后丢弃 | NO |
| `InfoSource` | — | varchar2(50) | TRUE | 信息来源 | 公告出处文字 (如"招股说明书"/"年报"), 因子无价值 | NO |
| `ParValueCurrencyUnit` | — | number(10) | TRUE | 每股面值货币单位 | [注 4] LB=1068, 解码后 1000=美元 / 1001=美分 / 1100=港元 / 1420=人民币元; A 股几乎全是 1420, 信息冗余不导出 | NO |
| `Sshares` | — | number(16,0) | TRUE | 1)S股(股) | 海外上市股拆分: 新加坡; 已并入 otherfloatshares 不单独导出 | NO |
| `Nshares` | — | number(16,0) | TRUE | 2)N股(股) | 海外上市股拆分: 纽约; 同上 | NO |
| `Dshares` | — | number(16,0) | TRUE | 3)D股(股) | 海外上市股拆分: 德国; 同上 | NO |
| `SRUnlistedShare` | — | number(16,0) | TRUE | 已发行未上市股份(股) | 已发行未上市股份, 因子价值低不导出 | NO |
| `OUnListedShares` | — | number(16,0) | TRUE | 其他未流通股(股) | 其他未流通股, 几乎全 NULL 不导出 | NO |
| `OtherRestrictedShares` | — | number(16,0) | TRUE | E.其他有限售(股) | 有限售合计 - 其他类别, NULL 率高不导出 | NO |
| `PromoterShares` | — | number(16,0) | TRUE | 1.发起人股(股) | 股改前披露格式 - 发起人股, 现代公司基本归零, 不导出 | NO |
| `StateShares` | — | number(16,0) | TRUE | 国家股(股) | 股改前格式 - 国家股 (与 stateholding 不同口径), 不导出 | NO |
| `SLegalPersonShares` | — | number(16,0) | TRUE | 国有法人股(股) | 股改前格式 - 国有法人股, 不导出 | NO |
| `DLegalPersonShares` | — | number(16,0) | TRUE | 境内法人股(股) | 股改前格式, 不导出 | NO |
| `FLegalPersonShares` | — | number(16,0) | TRUE | 外资法人股(股) | 股改前格式, 不导出 | NO |
| `RaisedLPShares` | — | number(16,0) | TRUE | 2.募集法人股(股) | 股改前格式, 不导出 | NO |
| `RaisedSLPShares` | — | number(16,0) | TRUE | 其中:募集国有法人股(股) | 股改前格式, 不导出 | NO |
| `NaturalPersonHoldLPShares` | — | number(16,0) | TRUE | 3.自然人法人股(股) | 股改前格式, 不导出 | NO |
| `StaffShares` | — | number(16,0) | TRUE | 4.职工股(股) | 股改前格式, 不导出 | NO |
| `RightsIssueTransferred` | — | number(16,0) | TRUE | 5.转配股(股) | 股改前格式, 不导出 | NO |
| `OtherNonListedShares` | — | number(16,0) | TRUE | 8.其他未流通股(股) | 股改前格式, 不导出 | NO |
| `AdditionalIssueUnlisted` | — | number(16,0) | TRUE | 5)增发未上市(股) | 股改前格式, 不导出 | NO |
| `RightsIssueUnlisted` | — | number(16,0) | TRUE | 6)配股未上市(股) | 股改前格式, 不导出 | NO |
| `Bshares` | — | number(16,0) | TRUE | B股_旧(股) | 旧口径 B 股, 已由 bsharestotal 取代, 不导出 | NO |
| `NonListedBShares` | — | number(16,0) | TRUE | 其中:未流通B股_旧 | 旧口径, 不导出 | NO |
| `NonListedRestrictedBShares` | — | number(16,0) | TRUE | 2)未流通B股(股) | 新口径未流通 B 股, 几乎全 NULL 不导出 | NO |
| `RestrictedBFloatShares` | — | number(16,0) | TRUE | 有限售B股(股) | NULL 率高不导出 | NO |
| `ChangeTypeDetail` | — | number(10) | TRUE | 股本变动原因类别明细 | 比 changetype 更细分的二级编码, 字典未公开 LB, 不导出 | NO |
| `OtherPromoterShares` | — | number(16,0) | TRUE | 其它发起人股(股) | 股改前格式, 全 NULL 不导出 | NO |
| `OtherFNonListedShares` | — | number(16,0) | TRUE | 7.其他外资股(股) | 全 NULL 不导出 | NO |
| `OtherAFloatShares` | — | number(16,0) | TRUE | 7)其他流通股份(股) | 全 NULL 不导出 | NO |
| `RestrinctStaffShares` | — | number(16,0) | TRUE | 其中:有限售流通股中职工股(股) | 全 NULL 不导出 (聚源原列名拼写 `RestrinctStaffShares`, 第一个 c 后少 a) | NO |
| `InsertTime` | — | date | TRUE | 发布时间 | 入库时间元数据, 不导出 | NO |
| `XGRQ` | — | date | FALSE | 更新时间 | 行更新时间, 用于 incr `since_col=t.XGRQ` 但不落 parquet | NO |
| `JSID` | — | number(19) | FALSE | JSID | 聚源内部 ID, 不导出 | NO |

字段统计:
- 官方 `LC_ShareStru` 列: **77 数据列 + 3 分组标题行 = 80**
- 本地落盘列: **44** (40 来自 LC_ShareStru + 1 派生 secucode (SecuMain) + 1 派生 secuabbr (SecuMain) + 1 派生 exchange (SecuMarket CASE) + 1 派生 change_type_name (CT_SystemConst.MS LB=1022))
- 缺列 (官方有, 本地未导出): **37** 中 **3** 元数据 (ID/InsertTime/JSID) + **2** 技术 ID/refresh (CompanyCode/XGRQ) + **1** 元信息 (InfoSource) + **1** 编码 (ParValueCurrencyUnit) + **1** 二级编码 (ChangeTypeDetail) + **29** 股改前/旧口径/海外细分/几乎全 NULL 字段
- 派生列 (本地有, 官方无, 来自 JOIN): **4** (`secucode, secuabbr, exchange` 来自 SecuMain + `change_type_name` 来自 CT_SystemConst)


## 10. 备注 (官方 [注 1] ~ [注 4])

| 编号 | 字段 | 说明 |
|---|---|---|
| 注 1 | `RestrictedAShares` / `NonResiSharesJY` / `RestrictAShareP` / `NonRestrictedShares` | 聚源在 LC_ShareStru 字典描述中明确: 标"披露"的字段为公司公告原始披露值 (`RestrictAShareP` / `NonRestrictedShares`), 标"计算"的字段为聚源依据股权登记日并考虑高管股锁定的实际情况计算所得 (`RestrictedAShares` / `NonResiSharesJY`). 两口径并存, 引用时必须明确选用 |
| 注 2 | `ChangeType` | 股本变动原因类别, 关联 `CT_SystemConst.DM` (LB=1022) 取 MS 中文. 完整枚举 (官方字典 `DM NOT IN (43,60,101,102,105,115,116,117,118,119,121,123,127,128,129,131,132,135)` 后剩 89 项): 1-A股发行 / 2-B股发行 / 3-A股发行基金配售上市 / 4-A股发行法人配售上市 / 6-A股上市 / 7-B股上市 / 8-送转股 / 10-配股除权 / 11-配股上市 / 12-转配股上市 / 17-非公开增发A股上市 / 18-非公开增发A股 / 19-定向增发法人股 / 20-增发A股 / 21-增发B股 / 22-增发A股上市 / 23-增发A股基金配售上市 / 24-增发A股法人配售上市 / 25-增发A股原股东配售上市 / 26-H股增发 / 27-增发B股上市 / 28-H股首发上市 / 29-超额配售H股上市 / 30-国家股配售 / 35-股份回购 / 40-吸收合并 / 44-以股抵债 / 45-职工股上市 / 46-STAQ/NET系统法人股上市 / 47-外资法人股上市 / 48-可转换债券转股 / 49-股权转让 / 50-面值拆细 / 51-其他 / 52-CDR发行 / 53-CDR上市 / 54-CDR增发 / 55-CDR增发上市 / 56-CDR配股除权 / 57-CDR配股上市 / 58-CDR超额配售上市 / 59-优先股转普通股 / 71-股权分置方案实施 / 73-股权分置股份追送 / 75-股权分置限售流通 / 77-股权分置增持 / 78-股权分置股东增持股份上市 / 79-配股限售流通 / 80-股权激励限售流通 / 81-因权证行权流通 / 82-发行前股份限售流通 / 83-转债转股限售流通 / 84-股权激励方案实施 / 89-延长限售锁定期 / 90-延长限售锁定期流通 / 91-B股转H股 / 100-授予限制性股票 / 103-员工持股计划 / 104-员工持股计划限售流通 / 106-D股增发 / 107-D股首发上市 / 108-超额配售D股上市 / 109-超额配售A股上市 / 110-GDR基础股票首发上市 / 111-GDR基础股票增发上市 / 112-超额配售GDR基础股票上市 / 113-GDR基础股票生成兑回 / 114-三板挂牌 / 130-高管股份减少 / 134-战略配售股份出借 / 136-战略配售股份归还 / 137-高管股份增加 / 138-股东承诺不减持 / 139-分红股份上市 / 140-超额配售B股上市 / 141-追溯更新 / 142-承诺不减持到期. 本地观测 64 个值 (见 §9 已知限制) |
| 注 3 | `CompanyCode` | 公司代码, 关联 `SecuMain.CompanyCode` 取上市公司交易代码 / 简称等; 本地 JOIN 后丢弃, 派生 `secucode + secuabbr + exchange` |
| 注 4 | `ParValueCurrencyUnit` | 每股面值货币单位, 关联 `CT_SystemConst.DM` (LB=1068, `DM IN (1000,1001,1100,1420)`) 取 MS 中文: 1000-美元 / 1001-美分 / 1100-港元 / 1420-人民币元. A 股几乎全是 1420, 本地未导出 |

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是事件/区间型数据。转日频 matrix 时必须按业务生效日做 merge-asof 或区间展开，并保留显式退出/失效状态；禁止用普通 reindex().ffill() 改变事件语义。
