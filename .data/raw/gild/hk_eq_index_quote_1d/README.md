---
matrix_schema:
  ann_date_col: trading_day
  biz_date_col: trading_day
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: trading_day
    biz_date: trading_day
    symbol: secu_code
---

# hk_eq_index_quote_1d — 港股+境外指数日行情

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

聚源境外指数行情专表 `QT_OSIndexQuote` 的本地落地, 含港股指数 (恒生系列) + 海外指数 (MSCI/S&P/各境外交易所)。港股研究需按 `secu_market = 72` 过滤。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | `QT_OSIndexQuote` (table_id=1172) + `HK_SecuMain` + `SecuMain` (双 LEFT JOIN) |
| 导出脚本 | gild_export.py (key=hk_index_quote_1d) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 港交所 + 全球境外交易所 (纽交所/纳斯达克/伦交所/东京等 20+ 市场) |
| 时间 | 1990 至今, 按年分区 |
| 频率 | 日频 (交易日) |

## 3. 数据组织形式

**OTV** — 指数 × 交易日 × OHLCV/涨跌多变量。`close_price` 接近 100% 覆盖, `open/high/low` 60-72% 空值 (境外指数多只披露收盘)。

## 4. 主键与唯一性

业务主键: `(secu_code, trading_day)` — 实测无重复。

## 5. 注意事项

1. 港股+境外混合, 港股研究必须 `secu_market = 72` 过滤; `exchange` 列全为 'OS', 无区分价值
2. `reveal_indices`/`reveal_insti_code`/`trans_currency` 2024 起全 NULL (源端停供)
3. OHLC 缺失普遍 (境外发布方多只披露 close), 非数据丢失是业务特性
4. `secu_code` 命名空间复杂: 港股恒生字母代码 + 海外数字编号 + L 后缀
5. 指数数量随时间增长 (1990 仅 68 个, 2024 达 1,264 个)
6. 币种维度不可靠, 港股指数默认 HKD, 海外走 `secu_market` 推断

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 2024 年行数 | 313,884 |
| 列数 | 17 |
| 2024 年指数数 | 1,264 |

## 字段定义

字段表展示 **本地实际导出列** (17 列: 4 列从 `SecuMain` / `HK_SecuMain` 取 + 13 列从 `QT_OSIndexQuote` 取). `QT_OSIndexQuote` 官方共 **18 列**, 未导出列 (4 列, 含物理主键 / 元数据) 在末节"未导出字段"列出.

### 本地导出列

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `COALESCE(HK_SecuMain.SecuCode, SecuMain.SecuCode)` | `secu_code` | varchar2(30) → object | 否 (业务主键) | 指数代码 | 通过 `IndexCode` 双 LEFT JOIN, `HK_SecuMain` 优先 (恒生系列), 否则取 `SecuMain` (国证港股通系列). 港股恒生指数字母代码 (如 `HSI`=恒生指数, `HSCEI`=恒生中国企业指数, `HSCNE`=恒生中国新经济指数, `HSAHP`=恒生 AH 股溢价指数), MSCI / 标普等用编号 (如 `106748`=MSCI 全球非日常消费品指数). | 是 |
| `COALESCE(HK_SecuMain.SecuAbbr, SecuMain.SecuAbbr)` | `secu_abbr` | varchar2(100) → object | 是 | 指数简称 | 中文简称 (如 `恒生指数` / `MSCI 全球非日常消费品指数` / `港股通中国金融`). | 是 |
| `COALESCE(HK_SecuMain.SecuMarket, SecuMain.SecuMarket)` | `secu_market` | number(10) → int64 | 否 | 证券市场代码 | **关键过滤维度**. 关联 `CT_SystemConst.LB=201` 获取市场全名. 实测 2024 主要分布: `72=香港联交所` (599 个指数) / `84=其他市场` (575 个) / `68=东京证交所` (17) / `77=纳斯达克` (15) / `78=纽交所` (12) / `79=美国其他` (5) / `86=巴黎` (2) / `85=伦敦` (2) / `76=美国证券交易所` (2) / `80=多伦多` (2) / `75=亚洲其他` (2) / 等共 20+ 市场代码. **港股研究只取 `secu_market = 72`**. | 是 |
| (派生) | `exchange` | varchar(2) → object | 否 | 交易所标签 | SQL 中 `CASE secu_market WHEN 3 THEN 'HK' ELSE 'OS' END` 派生. **实测 `WHEN 3` 分支从未命中**, 本列**全为 `'OS'`**, **无区分价值, 不建议消费**. 真正的港股 / 海外分流走 `secu_market = 72`. | 是 (但不实用) |
| `QT_OSIndexQuote.TradingDay` | `trading_day` | date → datetime64[us] | 否 (业务主键) | 交易日期 | 官方覆盖率 100%, 不可空. | 是 |
| `QT_OSIndexQuote.PrevClosePrice` | `prev_close` | number(19,4) → float64 | 是 | 前收盘(点/元) | 官方覆盖率 99.97%, 上一交易日收盘点位. | 是 |
| `QT_OSIndexQuote.OpenPrice` | `open_price` | number(19,4) → float64 | 是 | 今开盘(点/元) | 官方覆盖率 45.59% — 大量境外指数发布方不披露开盘点位 (MSCI / 多数海外指数). 实测 2024 空值率约 72%. | 是 |
| `QT_OSIndexQuote.HighPrice` | `high_price` | number(19,4) → float64 | 是 | 最高价(点/元) | 官方覆盖率 50.9%. 实测 2024 空值率约 61%. 与 `low_price` / `close_price` 可能存在反常 (`high < close` / `high < open`), OHLC 严格校验需放宽. | 是 |
| `QT_OSIndexQuote.LowPrice` | `low_price` | number(19,4) → float64 | 是 | 最低价(点/元) | 官方覆盖率 50.9%. 实测 2024 空值率约 61%. 与 `high_price` / `close_price` 可能存在反常 (`low > close` / `low > open`), OHLC 严格校验需放宽. | 是 |
| `QT_OSIndexQuote.ClosePrice` | `close_price` | number(19,4) → float64 | 是 | 收盘价(点/元) | 官方覆盖率 100%, **指数行情核心字段**, 几乎所有指数发布方都披露收盘点位. 实测 2024 全年 0 空值. | 是 |
| `QT_OSIndexQuote.TurnoverVolume` | `turnover_volume` | number(19,6) → float64 | 是 | 成交量(万股) | 单位 **万股**. 官方覆盖率 20.82% — 指数本身无成交, 仅成分股合计/复制 ETF 等场景下披露; 大量指数无此字段. 实测 2024 空值率约 96.5%. | 是 |
| `QT_OSIndexQuote.TurnoverValue` | `turnover_value` | number(19,6) → float64 | 是 | 成交额(万元) | 单位 **万元** (按指数计价币种, 港股指数为港币万). 官方覆盖率 25.76%. 实测 2024 空值率约 59%. | 是 |
| `QT_OSIndexQuote.ChangeOF` | `change_of` | number(19,4) → float64 | 是 | 涨跌(点) | 当日收盘相对昨收的**绝对**变化 (点数差). 官方覆盖率 99.96%. | 是 |
| `QT_OSIndexQuote.ChangePCT` | `change_pct` | number(19,6) → float64 | 是 | 涨跌幅(%) | 当日收盘相对昨收的**百分比**变化 (单位 %). 官方覆盖率 99.96%. | 是 |
| `QT_OSIndexQuote.RevealIndices` | `reveal_indices` | varchar2(200) → object | 是 | 指数索引(披露名) | [注2] 行情披露机构对接行情时的描述 / 简称, 多为英文 (如 `MSCI ACWI` / `S&P 500`), 与 `secu_abbr` 不完全一致. **2024 起源端停供, 1990-2023 覆盖率约 70%**, 实测 2024+ 全 NULL. 仅用于早期数据对接信息源调试. | 是 (2024+ 全空) |
| `QT_OSIndexQuote.RevealInstiCode` | `reveal_insti_code` | number(10) → float64 | 是 | 信息来源(机构编码) | [注3] 关联 `CT_SystemConst.LB=201` 获取披露机构全名, 实测高频值: `84=其他市场` / `72=香港联交所` / `68=东京` / `78=纽交所` / `77=纳斯达克` 等 (与 `secu_market` 同字典). **2024 起源端停供**. | 是 (2024+ 全空) |
| `QT_OSIndexQuote.TransCurrency` | `trans_currency` | number(10) → float64 | 是 | 交易币种 | [注4] 关联 `CT_SystemConst.LB=1548`, 实测高频值: `1000=美元` / `9901=本币` / `1100=港元`. 港股指数 (恒生系列) 大多为 NULL (默认 HKD). **2024 起源端停供**. | 是 (2024+ 全空) |

### 关联键 (SQL 内部使用, 不导出)

| 字段 | 中文名 | 备注 |
|---|---|---|
| `QT_OSIndexQuote.IndexCode` ↔ `SecuMain.InnerCode` (`SecuCategory=4`) | 指数内部编码 (境内主表) | [注1] `IndexCode <= 7 位` 走此关联, 主要为国证港股通系列等. number(10), 不可空, 覆盖率 100%. |
| `QT_OSIndexQuote.IndexCode` ↔ `HK_SecuMain.InnerCode` (`SecuCategory=4`) | 指数内部编码 (港股主表) | [注1] `IndexCode > 7 位` 走此关联, 主要为恒生系列 (InnerCode > 1,000,000). 与上述用 COALESCE 合并. |

### 未导出字段 (官方有但本地未落)

`QT_OSIndexQuote` 官方共 18 列, 本地导出 13 列 (`IndexCode` 用于关联). 其余 4 列未导出:

| 列名(官方) | 类型 | 中文名 | 不导出原因 |
|---|---|---|---|
| `ID` | number(19) | ID | 物理主键, 业务用 (secu_code, trading_day) 替代 |
| `IndexCode` | number(10) | 指数内部编码 | SQL 关联键, 已通过 COALESCE 解算为 `secu_code` / `secu_abbr` |
| `UpdateTime` | date | 更新时间 | 源表元数据, 增量管线另有 since_col 机制 (走 InsertTime / JSID) |
| `JSID` | number(19) | JSID | 源表元数据, 不进入业务消费 |
| `InsertTime` | date | 发布时间 | 源表元数据, 增量识别用, 不进入业务消费 |

## 备注汇总

来源: 官方字典 `remark_no = 注N` 字段, 完整文本.

### QT_OSIndexQuote

- **[注1]** `IndexCode` 指数内部编码: 当个数小于 7 位时, 与"证券主表 (SecuMain)"中的"证券内部编码 (InnerCode)"关联, 得到指数的代码、简称; 反之与"港股证券主表 (HK_SecuMain)"中的"证券内部编码 (InnerCode)"关联, 得到指数的代码、简称.
- **[注2]** `RevealIndices` 指数索引: 指行情披露机构披露该指数行情时对应的名称, 境外指数网站披露时多为英文描述.
- **[注3]** `RevealInstiCode` 信息来源: 与 `CT_SystemConst` 表中的 DM 字段关联, 令 LB = 201, 得到信息来源的具体描述. 完整 200+ 编码字典含: 10-上海期货交易所 / 11-能源中心 / ... / 68-东京证交所 / 72-香港联交所 / 75-亚洲其他 / 76-美国证券交易所 / 77-纳斯达克 / 78-纽交所 / 79-美国其他 / 80-多伦多 / 83-上交所 / 84-其他市场 / 85-伦敦 / 86-巴黎 / 87-法兰克福 / 88-欧洲其他 / 90-深交所 / 94-瑞士 / 95-阿姆斯特丹 / 161-意大利 / 240-马德里 / 320-莫斯科 等. (完整字典见 `.platform/scripts/gild_align/dict_cache/QT_OSIndexQuote.json` 的 RevealInstiCode.remark 字段).
- **[注4]** `TransCurrency` 交易币种: 与"系统常量表 (CT_SystemConst)"中的"代码 (DM)"关联, 令"LB=1548", 得到相应指数披露行情时采用货币的描述与代码. 无披露即为空.
