---
matrix_schema:
  symbol_col: secucode
  form: OV
  field_roles:
    symbol: secucode
---

# us_eq_stock_basicinfo — 美股证券主表

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

美国市场普通股 (SecuCategory=74) + ADR (SecuCategory=75) 的证券基本档案: 代码/名称/交易所/上市状态/上市日期/退市日期/ISIN 等。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | `US_SecuMain` (table_id=896) |
| 导出脚本 | gild_export.py (key=us_stock_basic) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | NYSE/NASDAQ/AMEX + OTC + 少量境外交易所 (~700 行非美主板) |
| 时间 | listeddate 1899-12-31 ~ 2026-05-11 (快照) |
| 频率 | 快照 (snapshot) |

## 3. 数据组织形式

**OV** — 一行一支美股证券, 列 = 静态属性。无时间维度。过滤 `SecuCategory IN (74, 75)` 仅含普通股 + ADR。

## 4. 主键与唯一性

业务主键: `innercode` — 69,540 行完全唯一。`secucode` 不唯一 (退市代码可被复用, 1,848 行重复), 历史关联务必用 innercode。

## 5. 注意事项

1. `secucode` 不唯一, 退市股代码可被新发行人复用
2. 含约 700 行非美主板境外证券, 严格美股需 `secumarket IN (76, 77, 78)` 二次过滤
3. `listeddate` 仅 14.32% 覆盖, 大量历史股票缺上市日 (尤其 OTC)
4. `chiname` 仅 11.94% 覆盖 (主要知名公司)
5. `listedsector` 仅 NASDAQ 有值, NYSE/AMEX/OTC 全 NaN
6. 当前在市 (listedstate=1) 22,191 行; 限三大主板在市约 5,543 行

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 69,540 |
| 列数 | 16 |
| 普通股 | 62,997 行 |
| ADR | 6,543 行 |

## 5. 字段定义

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | 否 | ID | 物理主键, 业务无意义 | ✗ |
| InnerCode | innercode | number(10) → int64 | 否 | 证券内部代码 | 聚源唯一标识, 本表主键 | ✓ |
| SecuCode | secucode | varchar2(15) → object | 否 | 证券代码 | 交易所 ticker; 可被复用 (非唯一) | ✓ |
| EngName | engname | varchar2(200) → object | 是 | 英文名称 | 官方覆盖率 99.99% (本地 6 行空) | ✓ |
| ChiName | chiname | varchar2(200) → object | 是 | 中文名称 | 官方覆盖率 11.94% (大部分美股无中文名) | ✓ |
| SecuAbbr | secuabbr | varchar2(100) → object | 是 | 证券简称 | 覆盖率 100% | ✓ |
| ChiSpelling | — | varchar2(100) | 是 | 拼音证券简称 | 仅 2.98% 覆盖, 本地未导出 | ✗ |
| SecuCategory | secucategory | number(10) → int64 | 是 | 证券类别 | 注1, 本表已过滤 IN (74, 75) | ✓ |
| — | secu_category_name | — → object | — | 证券类别中文 | JOIN `CT_SystemConst (LB=1177)` 派生 | ✓ (派生) |
| SecuMarket | secumarket | number(10) → int64 | 是 | 证券市场 | 注2, 含交易所代码 | ✓ |
| — | secu_market_name | — → object | — | 证券市场中文 | JOIN `CT_SystemConst (LB=201)` 派生 | ✓ (派生) |
| ListedSector | listedsector | number(10) → float64 | 是 | 上市板块 | 注3, 仅 NASDAQ 分板 (101/102/103), 其它市场为 NaN | ✓ |
| ListedDate | listeddate | date → datetime64[us] | 是 | 上市日期 | 覆盖率 14.32% (1899-12-31 ~ 2026-05-11) | ✓ |
| ListedState | listedstate | number(10) → int64 | 是 | 上市状态 | 注4, 100% 覆盖 | ✓ |
| — | listed_state_name | — → object | — | 上市状态中文 | JOIN `CT_SystemConst (LB=1176)` 派生 | ✓ (派生) |
| DelistingDate | delistingdate | date → datetime64[us] | 是 | 退市日期 | 仅终止/上市失败有值 (覆盖 8.75%) | ✓ |
| CompanyCode | companycode | number(10) → int64 | 否 | 公司代码 | 关联 LC_StockArchives 等公司维度表 | ✓ |
| InsertTime | — | date | 是 | 发布时间 | 本地未导出 | ✗ |
| UpdateTime | — | date | 否 | 更新时间 | 本地未导出 (增量同步可用此列) | ✗ |
| JSID | — | number(19) | 否 | JSID | 聚源内部增量游标, 本地未导出 | ✗ |
| ISIN | isin | varchar2(100) → object | 是 | ISIN代码 | 国际证券识别码, 覆盖 97.34% (本地 2,115 行空) | ✓ |

### 备注 (官方注释)

**[注1] SecuCategory 证券类别枚举** (`CT_SystemConst LB=1177`):
- 55 优先股 / 62 ETF基金 / 74 普通股 / 75 美国存托凭证 (ADR) / 78 临时证券 (Temporary) / 101 全球存托凭证 (GDR) / 201 其他存托凭证 (DR) / 202 无投票权的存托凭证 (NVDR) / 203 具有权益特征的证券 (Preferred Equity) / 204 权利 (Right) / 205 结构性产品 (Structured Products) / 206 单位证券 (Unit) / 207 权证 (Warrant) / 208 外国证券 (Alien/Foreign)
- **本地仅保留 74 (62,997 行) + 75 (6,543 行)**

**[注2] SecuMarket 证券市场枚举** (`CT_SystemConst LB=201`):
- 49 澳大利亚 / 55 巴西圣保罗 / 57 马来西亚吉隆坡 / 65 印尼 / 66 泰国 / 67 韩国首尔 / 68 东京 / 69 新加坡 / 70 台湾 / 76 美国证券交易所 (AMEX) / 77 美国纳斯达克 (NASDAQ) / 78 纽约证券交易所 (NYSE) / 80 加拿大多伦多 / 86 法国巴黎 / 87 德国法兰克福 / 94 瑞士 / 96 约翰内斯堡 / 114 德国证券交易所 / 190 韩国科斯达克 / 210 印度国家 / 280 菲律宾 / 290 印度孟买 / 320 俄罗斯莫斯科 / 360 纽交所群岛 (NYSE Arca) / 370 巴兹全球市场 (BATS) / 460 美国 OTC (OTCBB/OtherOTC) / 480 投资者交易所 (IEX) / 500 Cboe BZX US Equities Exchange / 620 胡志明市
- **本地分布 (top)**: 460-OTC (47,830) > 77-NASDAQ (12,685) > 78-NYSE (6,774) > 76-AMEX (1,524) > 其余境外市场 (~700)
- ⚠️ 即便过滤 `SecuCategory IN (74,75)`, 本表仍包含 ~700 行非美主板的境外证券 (新加坡/台湾/澳大利亚等). 严格美股请额外过滤 `SecuMarket IN (76, 77, 78)` 或 `IN (76, 77, 78, 360, 370, 460, 480, 500)`

**[注3] ListedSector 上市板块枚举** (`CT_SystemConst LB=207`):
- 101 纳斯达克全球精选市场 (NASDAQ-GS) / 102 纳斯达克全球市场 (NASDAQ-GM) / 103 纳斯达克资本市场 (NASDAQ-CM)
- 仅 NASDAQ 上市股票有值 (8.77%), NYSE/AMEX/OTC 等均为 NaN

**[注4] ListedState 上市状态枚举** (`CT_SystemConst LB=1176`):
- 1 上市 / 2 预上市 / 4 上市失败 / 5 终止 / 9 其他
- **本地分布**: 5 终止 (46,462) > 1 上市 (22,191) > 4 上市失败 (604) > 2 预上市 (229) > 9 其他 (54)
- 当前在市 (ListedState=1) 22,191 行; 限定 NYSE/NASDAQ/AMEX 主板在市 5,543 行

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。
