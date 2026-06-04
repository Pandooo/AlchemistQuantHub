---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: changedate
  symbol_col: secucode
  form: OTV
  field_roles:
    ann_date: infopubldate
    biz_date: changedate
    symbol: secucode
    indicator: changetype
    value: freefloatratio
    start_date: changedate
  start_date_col: changedate
  indicator_col: changetype
  value_col: freefloatratio
  state_semantics: event_state
  missing_semantics: requires_asof_state_expand
---

# cn_eq_stock_freefloat — A 股自由流通股本

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

A 股每次股本变动事件对应的 A 股流通股 / 非自由流通股 / 自由流通股快照 (含 5 类非活跃股细分 + 归档比例), 事件型非固定频率. 来源聚源 LC_FreeFloat (Type B 跨市场表, 自带科创板), snapshot 全量覆盖.

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | LC_FreeFloat (table_id=2555, 自由流通股本) |
| 导出脚本 | gild_export.py (key=free_float, type=snapshot) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 沪深 A 股 (含科创板 688*, 23,583 行 / 610 只), 不含北交所 |
| 时间 | 2005-01-01 至今 (官方), 本地从 1992 起 (49 行追溯更新) |
| 频率 | 事件型 (不定频, 随股本变动事件触发), 日更新 |

## 3. 数据组织形式

OTV (Object x Time x Value), 事件型 — Object=secucode, Time=changedate (股本变动日), Value=A 股总股本/流通 A 股/自由流通股/5 类非活跃股/归档比例. 非固定频率, 消费方需 ffill 到日频.

## 4. 目录结构

    cn_eq_stock_freefloat/
    ├── all.parquet          # 全量快照 (331,674 行, 20 列, 8.37 MB)
    └── README.md

## 5. 主键与唯一性

业务主键: `(secucode, exchange, changedate, changetype)`

全表 331,674 行 PK 唯一 (dup=0). 不可按 (secucode, changedate) 去重 (会丢失同日多事件).

## 6. 注意事项

1. 事件型不定频, 非日度切片 — 消费前必须 ffill 或按 PIT 切片
2. 5 项细分非活跃股 26% NULL (govinactfloats / nongovinactfloats / naturpersninactfloats / othrsharhldinactfloats / ifcompbhv), forgninactfloats 例外 (0% NULL)
3. adjfreefloatratio 是分级靠档后比例, 用于指数权重; 研究场景应优先用 freefloatratio (原始值)
4. freefloatratio 分母是 A 股总股本 (totalashare), 非流通 A 股 (afloats)
5. pre-2005 数据仅 49 行 (追溯更新), 不能作为常规消费窗口
6. 科创板已含 (Type B 跨市场表), 无需 STIB 补拉
7. 不含 B 股 / 港股 / 北交所
8. changetype 完整枚举 47 项, 本地观测 42 个

## 7. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 331,674 |
| 列数 | 20 |
| 文件大小 | 8.37 MB |
| 唯一 secucode | 5,466 (含科创板 610 只) |
| 交易所分布 | SH 124,835 / SZ 206,839 |
| 科创板行数 | 23,583 |
| 常规消费窗口 | 2005-01-01 起 |

## 3. 字段表 (本地 vs 官方)

> 列顺序按本地 parquet, 备注引用 §10 [注 N]. 官方 22 列, 本地落盘 20 列 (其中 18 列来自 LC_FreeFloat, 2 列派生自 SecuMain CASE/SecuCode + 1 列派生自 CT_SystemConst.MS LB=2222; ID/CompanyCode/InsertTime/UpdateTime/JSID 等元数据/技术列不导出).

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `SecuMain.SecuCode` | `secucode` | str (varchar2(10)) | TRUE | 证券代码 | JOIN SecuMain, 仅留 SecuCategory=1 (A股) + SecuMarket∈(83,90) | YES |
| `SecuMain.SecuAbbr` | `secuabbr` | str | TRUE | 证券简称 | 来自 SecuMain, 历史曾用名以最近一次为准 | YES |
| `SecuMain.SecuMarket` (decoded) | `exchange` | str | TRUE | 交易所 | 83→SH (含 688\* 科创板) / 90→SZ (含 300\* 创业板); 本地 CASE 翻译 | YES |
| `ChangeDate` | `changedate` | datetime64[us] | FALSE | 股本变动日期 | 业务时间, PK 组成; 同日多事件由 changetype 区分 | YES |
| `InfoPublDate` | `infopubldate` | datetime64[us] | TRUE | 信息发布日期 | 披露日, PIT 切片必用 (changedate 后 0\~60 日, 偶有早于 changedate 的预披露) | YES |
| `ChangeType` | `changetype` | int64 (number(10)) | FALSE | 股本变动类型 | [注 3] LB=2222, 详见 §10 注 3 完整 47 项枚举; 本地观测到 42 个值 | YES |
| `CT_SystemConst.MS` (LB=2222) | `change_type_name` | str | TRUE | 股本变动类型名称 | LEFT JOIN 派生; top: 999=其他 / 18=股东减持 / 99=股本结构无变动 / 33=高管股份变动 / 34=追溯更新 / 14=转债转股 / 17=股东增持 / 15=股权激励 | YES |
| `IfCompBhv` | `ifcompbhv` | float64 (number(10)) | TRUE | 本次变动是否属公司行为 | [注 4] 1=公司行为 / 2=非公司行为; 全表 NULL 率 26.21% (官方 value_rate=72.93%) | YES |
| `TotalAShare` | `totalashare` | float64 (number(18,2)) | TRUE | A 股总股本 (股) | 全表 NULL 率 0% | YES |
| `AFloats` | `afloats` | float64 (number(18,2)) | TRUE | 流通 A 股 (股) | A 股总股本中已解禁可交易部分; 全表 NULL 率 0% | YES |
| `InactiveFloats` | `inactivefloats` | float64 (number(18,2)) | TRUE | 非自由流通股本 (股) | A 股流通股中被认定为非活跃 (政府 / 大宗机构 / 外资锁定 / 自然人大额 / 其他) 的合计; 全表 NULL 率 0% |  YES |
| `GovInactFloats` | `govinactfloats` | float64 (number(18,2)) | TRUE | 其中:国有股东持有非自由流通股本 (股) | 5 项细分非活跃股之一; 官方 value_rate=72.93%, 全表 NULL 率 26.21% | YES |
| `NonGovInactFLoats` | `nongovinactfloats` | float64 (number(18,2)) | TRUE | 其中:境内非国有股东持有非自由流通股本 (股) | 5 项细分之一; 官方 value_rate=72.93%, 全表 NULL 率 26.21% (聚源原列名拼写 `NonGovInactFLoats`, 第二个 F 大写) | YES |
| `ForgnInactFloats` | `forgninactfloats` | float64 (number(18,2)) | TRUE | 其中:外资股东持有非自由流通股本 (股) | 5 项细分之一; 官方 value_rate=100%, 全表 NULL 率 0% (无外资锁定时填 0) | YES |
| `NaturPersnInactFloats` | `naturpersninactfloats` | float64 (number(18,2)) | TRUE | 其中:自然人股东持有非自由流通股本 (股) | 5 项细分之一; 官方 value_rate=72.93%, 全表 NULL 率 26.21% | YES |
| `OthrSharHldInactFloats` | `othrsharhldinactfloats` | float64 (number(18,2)) | TRUE | 其中:其他类型股东持有非自由流通股本 (股) | 5 项细分之一; 官方 value_rate=72.93%, 全表 NULL 率 26.21% | YES |
| `FreeFloats` | `freefloats` | float64 (number(18,2)) | TRUE | 自由流通股本 (股) | `freefloats = afloats - inactivefloats`; 全表 NULL 率 0% | YES |
| `FreeFloatRatio` | `freefloatratio` | float64 (number(10,6)) | TRUE | 自由流通比例 (%) | [注 5] `freefloatratio = freefloats / totalashare × 100` (注意分母是 A 股总股本, 不是 afloats); 全表 NULL 率 0% | YES |
| `AdjFreeFloatRatio` | `adjfreefloatratio` | float64 (number(10,6)) | TRUE | 自由流通比例(归档后) (%) | [注 6] 分级靠档后比例 (≤15 上取整, >15\~20→20, >20\~30→30, ..., >80\~100→100), 用于沪深 300 等指数权重档位; 全表 NULL 率 0% | YES |
| `AdjFreeFloats` | `adjfreefloats` | float64 (number(18,2)) | TRUE | 自由流通股本(归档后) (股) | [注 7] `adjfreefloats = totalashare × adjfreefloatratio / 100`; 全表 NULL 率 0% | YES |
| `ID` | — | number(19) | FALSE | ID | 主键 ID, 业务无用 | NO |
| `InnerCode` | — | number(10) | FALSE | 内部编码 | [注 1] JOIN SecuMain, 转 SecuCode 后丢弃 | NO |
| `CompanyCode` | — | number(10) | FALSE | 公司代码 | [注 2] 上市公司代码, 本表通过 InnerCode JOIN 已得 SecuCode, 此列冗余, 不导出 | NO |
| `InsertTime` | — | date | FALSE | 发布时间 | 入库时间元数据, 不导出 | NO |
| `UpdateTime` | — | date | FALSE | 修改时间 | 落地时间元数据, 不导出 | NO |
| `JSID` | — | number(19) | FALSE | JSID | 聚源内部 ID, 不导出 | NO |

字段统计:
- 官方 `LC_FreeFloat` 列: **22**
- 本地落盘列: **20** (18 来自 LC_FreeFloat + 1 派生 SecuCode (SecuMain) + 1 派生 exchange (SecuMarket CASE) + 1 派生 secuabbr (SecuMain) + 1 派生 change_type_name (CT_SystemConst.MS LB=2222), 净落盘 LC_FreeFloat 字段 = 16 / 22)
- 缺列 (官方有, 本地未导出): **6** (`ID, InnerCode, CompanyCode, InsertTime, UpdateTime, JSID` — 全部为元数据 / 技术 ID, 因子无价值)
- 派生列 (本地有, 官方无, 来自 JOIN): **3** (`secucode, exchange, secuabbr` 来自 SecuMain + `change_type_name` 来自 CT_SystemConst)


## 10. 备注 (官方 [注 1] ~ [注 7])

| 编号 | 字段 | 说明 |
|---|---|---|
| 注 1 | `InnerCode` | 内部编码, 关联 `SecuMain.InnerCode` 取证券交易代码 / 简称 / 交易所; 本地 JOIN 后丢弃, 派生 `secucode + secuabbr + exchange` |
| 注 2 | `CompanyCode` | 公司代码, 关联 `SecuMain.CompanyCode` 取上市公司交易代码 / 简称; 本表通过 InnerCode 已拿到证券维度, 此列冗余不导出 |
| 注 3 | `ChangeType` | 股本变动类型, 关联 `CT_SystemConst.DM` (LB=2222) 取 MS 中文; 完整枚举: 1-新股上市 / 2-增发 / 3-首发原股东限售上市 / 4-定向增发机构配售上市 / 5-一般法人配售上市 / 6-股权激励限售股份上市 / 7-追加承诺限售股份上市 / 8-战略投资者配售上市 / 9-社保转持 / 10-其他限售股份上市 / 11-转增 / 12-送股 / 13-送转股 / 14-转债转股 / 15-股权激励 / 16-权证行权 / 17-股东增持 / 18-股东减持 / 19-回购 / 20-以股抵债 / 21-合并 / 22-缩股 / 23-行使超额配售权 / 24-H股增发 / 25-H股转债转股 / 26-H股配股上市 / 27-境外上市 / 28-B股送股 / 29-B股转增 / 30-B股送转股 / 31-限售B股上市 / 32-股东变化导致股份结构变动 / 33-高管股份变动 / 34-追溯更新 / 35-配股上市 / 36-股权转让 / 37-GDR生成 / 38-GDR兑回 / 39-GDR首发上市 / 40-GDR增发上市 / 41-GDR超额配售上市 / 42-追加承诺限售股份 / 43-股权分置 / 44-重新上市 / 45-并股 / 46-拆股 / 47-ADS比例变动 / 99-股本结构无变动 / 999-其他. 本地观测 42 个值 (未见 12/13/28/30/38/47, 见 §9 已知限制) |
| 注 4 | `IfCompBhv` | 本次变动是否属公司行为; 1=公司行为 (如增发 / 转增 / 送股 / 股权激励 等公司主动行为), 2=非公司行为 (如股东自主增减持 / 司法转让 等) |
| 注 5 | `FreeFloatRatio` | 自由流通比例 (%) = 自由流通股本 (股) / **A股总股本** (股) × 100. **注意分母是 A 股总股本 (`totalashare`), 不是流通 A 股 (`afloats`)** |
| 注 6 | `AdjFreeFloatRatio` | 自由流通比例 (%) 按以下规则分级靠档:<br>• 自由流通比例 ≤ 15: 上调至最接近的整数值<br>• 15 < 比例 ≤ 20: 归档为 20<br>• 20 < 比例 ≤ 30: 归档为 30<br>• 30 < 比例 ≤ 40: 归档为 40<br>• 40 < 比例 ≤ 50: 归档为 50<br>• 50 < 比例 ≤ 60: 归档为 60<br>• 60 < 比例 ≤ 70: 归档为 70<br>• 70 < 比例 ≤ 80: 归档为 80<br>• 80 < 比例 ≤ 100: 归档为 100<br>用于沪深 300 等指数权重的档位归档 |
| 注 7 | `AdjFreeFloats` | 自由流通股本 (归档后) (股) = A 股总股本 (股) × 自由流通比例 (归档后) (%) / 100 |

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是事件/区间型数据。转日频 matrix 时必须按业务生效日做 merge-asof 或区间展开，并保留显式退出/失效状态；禁止用普通 reindex().ffill() 改变事件语义。
