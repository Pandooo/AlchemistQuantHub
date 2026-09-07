# 美股数据表映射

> 聚源 JYDB 美股数据库 (分类 ID=105)。所有证券维度表通过 `US_SecuMain` 关联 (InnerCode)，
> 公司维度表通过 `US_CompanyInfo` 关联 (CompanyCode)。
>
> **十大板块**: 基本资料(157) / 财务数据(158) / 行情交易(159) / 融资分红(160) / 公告资讯(161) /
> 人力资源(162) / 行业板块(555) / 股东股本(556) / 盈利预测(557) / 公司会议(558) / 公司行为(4065)。
>
> 当前已对接: **基本资料 + 财务数据 + 行情交易 + 融资分红 + 盈利预测 + 行业板块 + 公司行为** 共 25 张表 (2026-09-05)。

## ⚠️ 美股三条硬约束 (写 SQL / 用数据前必读)

### 1. secucode 不是主键 — 必须用 innercode

美股退市公司的 ticker 会被新发行人复用 (主表实测 1,848 行 secucode 重复)。
**所有美股表的 unique_key 一律以 `innercode` 打头**，跨表关联、拼接历史行情一律走 innercode。
`secucode` 只作可读展示与当期截面对齐用。

### 2. US_SecuMain 是"美国等境外市场"主表 — 不等于美股

主表含约 700 行非美交易所证券 (新加坡 176 / 台湾 146 / 澳洲 43 / 马来西亚 39 / 加拿大 35 …)。
导出 SQL **不在库侧裁剪市场**，保留 `secumarket` 列由消费端过滤:

| SecuMarket | 市场 | SecuMarket | 市场 |
|---|---|---|---|
| 76 | 美国证券交易所 (AMEX) | 91 | 美国 OTCBB |
| 77 | 纳斯达克 (NASDAQ) | 92 | 美国 Other OTC |
| 78 | 纽约证券交易所 (NYSE) | 360 | NYSE Arca |
| 79 | 美国其他交易市场 | 370 | BATS |
| 460 | 美国 OTC (OTCBB + OtherOTC 合口径) | 420/430/440 | NYSE Chicago / NYSE National / NASDAQ OMX BX |

> 严格三大主板口径: `secumarket IN (76, 77, 78)`；实测在市 (listedstate=1) 约 5,500 只。
> 全主表 69,930 行中 OTC 占 48,053 行 (69%)，做研究池务必先过滤。

### 3. 复权: 字典无因子表, 但库内有未收录的复权行情表 (2026-09-04 更正)

聚源美股库**数据字典**不提供类似港股 `HK_AdjustingFactor` / A股 `QT_StockAdjustFactor` 的复权因子表,
`US_DailyQuote` 是未复权行情 —— 但库里实际存在一张**字典未收录**的
**`US_AdjustedDailyQuote` (美股复权日行情)**, 直接给复权后的 OHLC, 见下文行情交易章节。
复权因子 = 复权价 / 同日未复权价, 由消费端在 matrix 层推导。

> ✅ **2026-09-04 probe 实证: 该表覆盖 1980-07-28 ~ 2026-09-02**, 比未复权 `US_DailyQuote`
> (1990 起) 还早 10 年 —— **"2015 年前美股复权聚源做不了"的旧结论就此作废**, 长历史复权
> 不必再依赖 CRSP / FMP。1980-1989 段只有复权价没有未复权价, 算不出因子, 但后复权价本身的
> 收益率即含权收益率, 可直接用。

自建复权链 (交叉校验基准; 现金分红金额等事件明细仍只能从这里拿) 需要三张表合起来:

| 事件 | 表 | 关键字段 | 起始 |
|---|---|---|---|
| 现金分红 / 股票股利 | `US_Dividend` | ExRightDate, DividendPS, BonusType | 2015-03-26 |
| 拆股 / 并股 / 送红股 | `US_CapEvents` | ExDiviDate, SharechangeRatioX:Y, **AdjustmentFactor** | 2016-10-27 |
| ADR 比例变更 | `US_ADRRatioChange` | EffectiveDate, CurrentADRRatio / BeforeADRRatio | 2019-12-19 |

> **时间覆盖缺口**: 三表最早只到 2015/2016/2019，而行情从 1990 年起。
> **2015 年之前的美股复权无法用聚源自建** —— 长历史复权需外部源 (CRSP / FMP)。

### 4. 美股指数成分: 概念板块表确定有; 指数成分表待查 (2026-09-04)

**已确定**: `US_ConceptComponent` (分类 555, key `us_stock_concept`) 里有 ——
`ConceptCode` (LB=1827) 的 **101=标普500 / 102=纳斯达克100 / 103=道琼斯工业 / 104=罗素1000**,
带 `InDate` / `OutDate` / `Flag`, **含进出历史**, 可还原任意时点成分快照。
⚠️ 只有这 4 个, 没有罗素2000 / 标普400 / 标普600。

**待查**: `LC_IndexComponent` (key `index_members`) 是否**也**含美股 —— **本地缓存回答不了这个问题**。

> ⚠️ **一次无效推理的记录 (2026-09-04, 用户纠正)**: agent 曾查本地 `cn_eq_index_members`
> 缓存, 见 `stockexchange` 只有 SH/SZ, 就断言"聚源 LC_IndexComponent 不含美股"。
> **该推理无效** —— 两条导出 SQL 本身就在库侧屏蔽了美股:
>
> | SQL | 屏蔽机制 |
> |---|---|
> | `_sql_index_members` | `WHERE stk.SecuMarket IN (83, 90)` **且** `JOIN SecuMain` |
> | `_sql_index_weight` | 无市场过滤, 但 `JOIN SecuMain` (INNER) |
>
> 美股证券登记在 **`US_SecuMain`**, 不在 `SecuMain` —— INNER JOIN `SecuMain` 会把美股成分
> 全部丢掉。所以本地缓存**无论源表如何都看不到美股**, 拿它反推源表覆盖是循环论证。
> 同一轮里 agent 还把权重表的 `OTHER` (43.7%) 误判为北交所, 实际主体是**债券**
> (stockcode 前缀 102/112/012, indexcode 为 H11015/M11096 等中证债券指数;
> `000300USD13`/`000300HKD00` 是沪深300 的外币计价版本)。
>
> **教训**: 库侧裁剪的后果在缓存里不可见 —— 缓存只显示"导出了什么", 不显示"被裁掉了什么"。
> 判断源表覆盖必须去库里查。这条直接催生了[[全表导出铁律]] (见 SKILL.md)。

已加 probe 到库侧分辨 (判据用 innercode 段位 + 两个主表命中率, 不依赖 JOIN 假设):

```bash
python3 gild_export.py --probe --only index_members
```

## 基本资料 (分类 157, 7 表全对接)

| 表名 | table_id | 中文名 | 关联字段 | 导出 key | 数据范围 | 说明 |
|------|---------|--------|---------|---------|---------|------|
| **US_SecuMain** | 896 | 美股证券主表 | InnerCode / CompanyCode | `us_stock_basic` | 1899-12-31 至今 | 全表关联枢纽; 代码/名称/市场/上市板块/上市状态/ISIN |
| US_CompanyInfo | 895 | 美股公司概况 | CompanyCode | `us_company_info` | 日更新 | 公司名/地址/成立日/注册地/业务简介; 4 个 clob 字段 |
| US_SecuMarking | 2838 | 美股证券标识 | InnerCode | `us_stock_marking` | 全量 | 交易币种 / 最新 ADR 比例 / 是否首发 / 是否双重上市 / 最新年报年 |
| US_ADRRatioChange | 2846 | 美股ADR比例变更 | InnerCode | `us_stock_adr_ratio` | 2019-12-19 至今 | ADR 历次比例变动; 等同一次拆并股, 复权必并入 |
| US_SecuChanges | 2171 | 美股证券事项变更 | InnerCode | `us_stock_secu_changes` | 1921-01-01 至今 | 代码变更(1201) / 上市状态变更(1101) / ADR兑换比例变更(1202) |
| US_CompanyChanges | 2172 | 美股公司事项变更 | CompanyCode | `us_company_changes` | 中概股全历史 + 其余 2017 起 | 公司名称(1300) / 地址(1400) / 其他(9900) 变更 |
| US_CodeRelationship | 2174 | 美股代码关联 | InnerCode ↔ RelatedInnerCode | `us_stock_code_rel` | 2008-03-06 至今 | 交易所/板块迁移前后 innercode 对应; **拼接跨市场连续行情必读** |

### SecuCategory 全类别口径 (LB=1177)

导出**不过滤** SecuCategory。主表实际取值:

| DM | 类别 | DM | 类别 |
|---|---|---|---|
| 74 | 普通股 | 101 | 全球存托凭证 (GDR) |
| 75 | 美国存托凭证 (ADR) | 201-208 | 其他存托凭证 (DR) |
| 55 | 优先股 | 78 | 临时证券 (Temporary) |
| 62 | ETF 基金 | | |

### 常量表 (CT_SystemConst) LB 对照

| 字段 | LB | 字段 | LB |
|---|---|---|---|
| SecuCategory | 1177 | ListedState | 1176 |
| SecuMarket | 201 | ListedSector | 207 (101 NASDAQ-GS / 102 GM / 103 CM) |
| Currency / DividendUnit / IssuePriceCurrency | 1068 | CompanyType | 2261 |
| IfInitialIssue / IfDuallisting / IfEffected | 999 (1=是 2=否) | EstablishmentDatePreci | 102 |
| InfoSource | 1968 (IVALUE=1) | CodeDefine | 2137 |
| Event / EventType (证券+公司变更) | 2130 (**需 IVALUE 区分**, 故不 JOIN, 直接用表内 EventDes/EventTypeDes) | | |
| BonusType | 2309 | DisReportType | 2306 |
| SpecFiscalYearMark | 2307 | CapEvents.EventType | 2264 |
| IssueProcess | 1722 | IssueMethod | 2253 |
| RaisingMethod | 1021 | ComplEveIssBenchmark | 2308 |

## 行情交易 (分类 159, 2 表)

| 表名 | table_id | 中文名 | 关联字段 | 导出 key | 数据范围 |
|------|---------|--------|---------|---------|---------|
| US_DailyQuote | 903 | 美股日行情 | InnerCode | `us_stock_quote_1d` | 字典声明 1990-01-02 至今 (导出不预设起点, 见下) |
| **US_AdjustedDailyQuote** | — (字典未收录) | 美股复权日行情 | InnerCode | `us_stock_adj_quote_1d` | **1980-07-28 至今** (7024 万行, 实测) |

字段: `TradingDay / Open / High / Low / Close / PrevClosePrice / AvgPrice / Volume /
TurnoverValue(万) / ChangeOF / ChangePCT / EPSTTM / MarketCap / ShareOST`

> - **未复权**价格，复权自建见上文第 3 条
> - `AvgPrice` = 成交额 / 成交量 (聚源口径)
> - `TurnoverValue` 单位是**万**
> - 行情表本身不带 SecuCategory / SecuMarket，需 JOIN US_SecuMain 带出

### US_AdjustedDailyQuote — 字典未收录的复权日行情 (2026-09-04 接入)

**来源**: 数据字典 (dd.gildata.com) 搜不到此表, 表结构以用户提供的建表 DDL 为准。
浏览 `browse_gildata.py` 时不要期望能查到它 —— 字典与库不同步是既成事实, 新表以 DDL 为准。

字段 (源表 11 列, 导出 11 列):

| 源列 | 类型 | 注释 | 导出列 | 说明 |
|---|---|---|---|---|
| INNERCODE | NUMBER(10) NOT NULL | 证券内部编码 | `innercode` | 主键第 1 段 |
| TRADINGDAY | DATE NOT NULL | 交易日期 | `tradingday` | 主键第 2 段 / 分区列 |
| REHABILITYPE | NUMBER(10) NOT NULL | 复权类型 | `rehabilitype` | 主键第 3 段; 字典 1=前复权 / 2=后复权 / 3=不复权, **本库实存只有 1 和 2** |
| CLOSEPRICE | NUMBER(19,4) NOT NULL | 收盘价 | `closeprice` | 复权后 |
| OPENPRICE | NUMBER(19,4) | 开盘价 | `openprice` | 可空 |
| HIGHPRICE | NUMBER(19,4) | 最高价 | `highprice` | 可空 |
| LOWPRICE | NUMBER(19,4) | 最低价 | `lowprice` | 可空 |
| UPDATETIME | DATE NOT NULL | 更新时间 | `updatetime` | 增量水位 (见下) |
| ID / JSID / INSERTTIME | — | 库内技术列 | 不导出 | 与业务无关 |

> ⚠️ **列名是 `REHABILITYPE`，不是 `RehabilityType`** —— 源表少写一个 T。按常规拼写写 SQL 会
> `ORA-00904: 标识符无效` (2026-09-04 首次 probe 实际踩到)。落盘列名 `rehabilitype`。

导出 SQL 另 JOIN `US_SecuMain` 带出 `secucode / secumarket / secucategory` (与其余美股表一致)。

**主键**: 源表 `UNIQUE INDEX IX_US_ADJUSTEDDAILYQUOTE (INNERCODE, TRADINGDAY, REHABILITYPE)`
明确给出, 无需像 dividend / cap_events 那样实测校正。

**复权类型取值 — 2026-09-04 probe 已实测**:

`CT_SystemConst` 全库搜 `MS LIKE '%复权%'` 得三组候选, 其中 **LB=2311 名为"复权类型"**,
与该列中文注释逐字吻合, 且唯一含三值 (另两组只有前/后复权):

| LB | 常量名 | 取值 |
|---|---|---|
| **2311** | **复权类型** ← 本列 | **1=前复权 / 2=后复权 / 3=不复权** |
| 2544 | 复权方式 | 1=前复权 / 2=后复权 |
| 2545 | 复权标准 | 1=精确复权 / 2=比例复权 |

导出 SQL **不 JOIN 常量表派生名列** —— 与 `us_stock_quote_1d` 带 `secucategory` 却不带解码名
一致 (大表少一次 hash join), 映射查本表即可。

### 2026-09-04 probe 实测结果

```bash
python3 gild_export.py --probe --only us_stock_adj_quote_1d   # 复跑用
```

| 项 | 实测 |
|---|---|
| 实存复权类型 | **只有 1=前复权 与 2=后复权, 无 3=不复权** |
| 行数 | 每类型各 **35,122,570**, 合计 **70,245,140** |
| 证券数 | 25,777 只 |
| 时间覆盖 | **1980-07-28 ~ 2026-09-02** (比未复权行情早 10 年) |
| 逐年量级 | 1980-1996 极小 (年 109 ~ 8,924 行); 1997 起 37 万/年; 2021 起 250 万+/年; 峰值 2024 年 319 万 |
| **孤儿行** | **2,574,993 (7.3%) 的 innercode 不在 US_SecuMain** —— 故 SQL 用 LEFT JOIN, 见下 |
| openprice 空值 | 6,463 (可忽略) |
| 最新 UpdateTime | 2026-09-04 06:55 (日更) |

**复权方向已用 AAPL 2020-08-31 的 4:1 拆股窗口证实** (innercode 7006136):

| 交易日 | 未复权 close | type=1 | 比值 | type=2 | 比值 |
|---|---|---|---|---|---|
| 2020-08-28 (拆股前) | 499.23 | 120.9557 | 4.1274 | 29,036.48 | 58.16 |
| 2020-08-31 (拆股后) | 129.04 | 125.0575 | 1.03185 | 29,984.56 | 232.37 |

- **type=1 前复权, 锚定最新日**: 4.1274 = 4 (拆股) × 1.03185 (拆股后至今累计分红),
  而 1.03185 正是拆股当日的比值 —— 两边自洽。
- **type=2 后复权, 锚定上市首日**: 232.37 / 58.16 = 3.996 ≈ 4; 232 倍也对得上 AAPL 自 1980 年
  2×2×2×7×4 = 224 倍拆股再叠分红。

### 复权语义实证 (2026-09-04, AAPL 样本 + 本地分红表交叉验证)

**复权公式已解出** (非推测, 逐位吻合):

```
f(t) = ∏_{除息日 s > t} (1 - d_s / P_{s-1})  ×  1 / 累计拆股比
       P_{s-1} = 除息日前一交易日的未复权收盘价, d_s = 每股现金股息
```

| 事件 | 是否含 | 证据 |
|---|---|---|
| 拆股 / 并股 | ✅ | 前复权因子跨 2020-08-31 精确 `0.250000` (AAPL 4:1) |
| 现金分红 | ✅ | 用本地 `us_eq_stock_dividend` 取 AAPL 2020-09-03 后 24 次除息, 配 `us_eq_stock_quote_1d` 的前收盘价, 累乘得 `0.969138` —— 与 probe 实测前复权因子**逐位相同 (偏差 0.0000%)** |
| 送红股 / 配股 | ❓ 未验证 | 样本窗口内无此类事件; 公式结构上属同类调整, 但无实测支持, 不下断言 |

**是不是全收益价格**: 在**收益率意义上是**。除息日 `f(t)/f(t-1) = 1/(1-d/P_prev)`, 正好把分红加回,
故复权价的收益率序列 = 分红再投资的全收益率。三点限定: ① **税前** (不扣股息税);
② 再投资假设是"除息日按除息价再投资" (比例法, 非派息日实际到账现金);
③ **前复权价的绝对水平无经济含义**, 只有收益率有意义 (后复权价的水平才是"上市首日 1 元至今的累计价值")。

#### ⚠️ 两条使用限制 (消费前必读)

**① type=2 后复权有因子噪声, 日频不可直接用。** 实测对比:

| | 无事件日因子稳定性 | open/close 因子一致性 | 跨 4:1 拆股日 |
|---|---|---|---|
| type=1 前复权 | 恒定到 6 位小数 (`0.242284` / `0.969138`) | 偏差 < 0.0001% | 精确 `0.250000` |
| type=2 后复权 | **逐日漂移** (拆股前 3 日 +0.05%, 拆股后 4 日 +0.24%) | **最大差 0.18%** | `0.250305` (偏 0.12%) |

日收益率标准差约 2%, 这 0.1~0.2% 的因子噪声会污染约十分之一的信噪比 ——
**日频收益率一律用 type=1**; type=2 仅适合看长期累计水平, 或落地后查清噪声成因再用。

**② type=1 的价格水平不是 PIT 安全的。** 前复权锚定最新日, `P_adj(t)` 依赖 t 之后的全部分红 ——
一次新分红会改写整条历史的价格水平。但**收益率是 PIT 安全的**: 相邻两日比值只依赖这两日之间的事件,
未来分红在分子分母上抵消。所以算收益率用 type=1 无妨, 但任何用到**价格绝对水平**的逻辑
(价格阈值 / log price 水平项 / 与市值相乘) 都不能用前复权 —— 那种场景用未复权价, 或用后复权价并接受其噪声。

**扩样本复核已完成 (2026-09-04 落地后, 2023-2025 随机 130 只 / 13 万行匹配)** ——
7 天单票窗口的结论被证实且量化:

| | 无事件日因子恰好不变的占比 | 小幅变动 (<0.5%) 的 std |
|---|---|---|
| type=1 前复权 | **58.4%** | 0.0169% |
| type=2 后复权 | 41.9% | **0.1333%** (前复权的 **7.9 倍**) |

日收益率 std 约 2%, type=2 这 0.13% 的因子噪声约占收益率标准差的 **6.7%**。
噪声成因未查明 (疑似聚源后复权用逐日累乘实现导致误差累积, 40 年约 1 万个交易日),
**在查明前 type=2 只用于看长期累计水平, 日频一律用 type=1**。

### 三个落地口径决策

**① LEFT JOIN 而非 INNER JOIN** —— 7.3% 的行 innercode 不在 `US_SecuMain`, INNER JOIN 会静默丢掉
515 万行 (落地实测 5,149,986 = 257 万 × 两种复权类型)。innercode 才是主键 (见硬约束 1),
secucode 只作展示, 故保留孤儿行, 其 `secucode / secumarket / secucategory` 为 NULL。
`SELECT` 的 innercode 也从 `aq` 取而非 `sm`, 否则孤儿行主键会变 NULL。

**孤儿成因 (2026-09-04 落地后排查)**: 2020-2026 区间涉及 **863 个 innercode**, 与正常 innercode
**无交集** (不是"曾登记后被删"); 其中 **399 只在 2026 年仍有全年行情** (115,310 行,
01-02 ~ 09-02) —— **不是退市清理, 是 `US_SecuMain` 本身有覆盖缺口**。
innercode 数值范围与正常票几乎完全重叠 (7,000,003~7,148,417 vs 7,000,001~7,148,581),
但中位数明显偏小 (7,011,344 vs 7,093,430), 即偏向更早录入的证券。

> ⚠️ **连带问题 (待远端确认)**: 这批 innercode 在 [[us_eq_stock_quote_1d]] 本地缓存中**同样不存在**,
> 而该数据集的 SQL 用的是 **INNER JOIN**。本地无法区分两种成因: (a) `US_DailyQuote` 源表本就没有
> 这些证券 → 与 JOIN 无关; (b) 源表有、被 INNER JOIN 过滤 → **未复权行情少了数据, 该改 LEFT JOIN 重导**。
> 已为 `us_stock_quote_1d` 加 `probe_fn`, 远端跑
> `python3 gild_export.py --probe --only us_stock_quote_1d` 即可分辨。

**② 两种复权类型全导** (2026-09-04 用户决策) —— 不在库侧裁剪, 忠实源表, 消费端按 `rehabilitype` 过滤。
代价是搬运量翻倍 (约 1.2-1.6GB / 27 封邮件)。备选方案"只导后复权"信息上等价
(前复权 = 后复权 × 最新raw / 最新后复权), 但未采纳。

**③ 增量水位 UpdateTime, 且两种类型增量成本不同**:
- **type=2 后复权锚定上市首日, 历史值恒定**, 增量只追加新交易日。
- **type=1 前复权锚定最新日**, 当天除权除息的票会被重算全部历史 —— 但只波及当天有事件的票,
  不是全表。美股日均约 80 起分红事件, `-i 10` 估计拉回 240 万行 / 约 35MB, **日常增量可行**。
- 按 `TradingDay` 增量则会漏掉这些回溯重算行, 所以水位必须是 `UpdateTime`。

**性能注意**: 源表索引前导列是 `INNERCODE`, 按 `TradingDay` 过滤走不了索引 ——
**每个年份 = 一次全表扫描** (probe 实测单次约 12-18 秒)。`year_start` 取 probe 实测的 **1980**,
不像 `us_stock_quote_1d` 那样保守留 1960 空扫。

**增量水位是 UpdateTime, 不是 TradingDay** (与 `us_stock_quote_1d` 的有意差异):
复权价是回溯性数据 —— 一次拆股会重算该证券**全部历史**复权价, 按 TradingDay 增量只抓得到新交易日,
会漏掉旧年份被重算的行。故 DATASETS 声明 `incr_pub_col=aq.UpdateTime`, 且 `updatetime` 列落盘,
供本地 merge 判定版本新旧。`gild_merge_incr.py` 对 by_year 是"绝不按日期截断 + merge_key 去重",
所以跨年回溯修订能安全并入对应年份文件。

## 📊 实测落地状态 (2026-09-03 首导 / 2026-09-04 更新)

字典有表 ≠ 本聚源实例有数据。14 个数据集实跑结果:

| 导出 key | 数据集 | 实测行数 | 状态 |
|---|---|---|---|
| **us_stock_adj_quote_1d** | us_eq_stock_adj_quote_1d | **70,245,140** (1980-2026, 47年, 1.4GB, 前后复权各半) | ✅ 已落地 (09-04) |
| us_stock_quote_1d | us_eq_stock_quote_1d | **34,351,438** (1990-2026, 37年, 1020MB) | ✅ 已落地 |
| us_stock_dividend | us_eq_stock_dividend | 194,184 (14,461 只) | ✅ 已落地 |
| us_stock_basic | us_eq_stock_basicinfo | 116,338 (全 15 类证券) | ✅ 已落地 |
| us_stock_marking | us_eq_stock_marking | 49,216 | ✅ 已落地 |
| us_stock_secu_changes | us_eq_stock_secu_changes | 16,828 | ✅ 已落地 |
| us_stock_cap_events | us_eq_stock_cap_events | 7,909 (5,516 只, 2016-10起) | ✅ 已落地 |
| us_stock_code_rel | us_eq_stock_code_rel | 649 | ✅ 已落地 |
| us_company_info | us_eq_company_info | **0** | ❌ 实例无数据 |
| us_company_changes | us_eq_company_changes | **0** | ❌ 实例无数据 |
| us_stock_adr_ratio | us_eq_stock_adr_ratio | **0** | ❌ 实例无数据 |
| us_stock_ipo | us_eq_stock_ipo | **3,774** (2005-2026 定价日) | ✅ 已落地 (09-04, 原为 0 行) |
| us_stock_concept | us_eq_stock_concept | — | ⏳ 代码就绪待导出 (09-04 接入) |
| us_stock_industry | us_eq_stock_industry | — | ⏳ 代码就绪待导出 (09-04 接入) |

> **`us_stock_ipo` 已回灌** —— 2026-09-03 首轮导出 0 行、判为"实例无数据"; 2026-09-04 随复权表
> 同批重导得到 3,774 行。**这说明"实例无数据"是可变状态, 不是永久结论** ——
> 剩下 3 个 (`us_company_info` / `us_company_changes` / `us_stock_adr_ratio`) **值得一并复测**,
> 各自量小, 一次 `--only us_company_info us_company_changes us_stock_adr_ratio` 即可确认。
>
> 3 个 0 行数据集的 SQL 与 DATASETS 条目**保留**（导出能力就绪），raw_registry 注册也保留但已打
> `无数据`/`待补` tag + description 标注。数据回灌后直接重跑 `--only <key>` 即可，无需改代码。
> `validate_import.py --all` 会对这 3 个报「文件不存在」，属预期。

### 实测校正的两处主键 (窄键会误判真实数据为重复)

| 数据集 | 原声明 | 实测校正后 | 原因 |
|---|---|---|---|
| us_eq_stock_dividend | `innercode+bonustype+exrightdate` (误报 1,040 重复) | + `dirdecipubldate`+`dividendps`+`dividendpayabledate` (0 重复) | 同一除息日可有**多笔派息** (常规+特别股息 / 分期派发)。例: JOYY 2020-12-10 有 0.310 与 0.200 两笔 |
| us_eq_stock_cap_events | `innercode+eventcode+exdividate` (误报 31 重复) | + `pubdate`+`eventtype` (0 重复) | 同一事件可有**多次公告修订** (除权日与调整因子相同, pubdate 不同)。消费时取最新 pubdate |

### 其他实测发现

1. **行情原缺失 2019-2025 共 7 年已补齐** —— 本次重导后 1990-2026 连续无缺口。
2. **1960-1989 逐年 0 行** —— 以 year_start=1960 扫描确认聚源库内美股行情实际始于 1990（空文件已清理）。
3. **分红派息币种非恒为美元** —— 美元 124,045 / 加拿大元 18,544 / 日元 13,015，跨币种统计前必须按 `dividendunit` 换算或过滤。
4. **cap_events 复杂事件字段全空** —— `complexevents*` / `compeveo*` / `compeves*` 共 12 列在本实例无数据；`adjustmentfactor` 覆盖 96%。
5. **basicinfo `listeddate` 仅 17.3% 覆盖** —— OTC 与历史证券大量缺上市日，`validate_import.py` 会报空值率 82.7% 告警，属已知数据特性非导入缺陷。
6. **secucode 重复 2,928 行**（全类别口径下比旧口径 1,848 行更多）—— 再次印证 innercode 主键的必要性。

## 全量口径 (无主观日期截断)

所有 11 个数据集导出的都是**库里有多少拉多少**，不做任何人为时间裁剪:

- **10 个 snapshot 表** — SQL 中**零 WHERE 子句**, 一次全表导出 (类别/市场/日期均不过滤)。
- **1 个 by_year 表** (`us_stock_quote_1d`) — 唯一日期条件是分年切片 `EXTRACT(YEAR FROM q.TradingDay) = :year`,
  年份区间 `[1960, 当前年+1]`, 空年份跳过不中断。

> ⚠️ **历史坑 (2026-09-03 修复)**: `gild_export.py` 有个 A 股导向的全局默认 `YEAR_START = 1990`,
> 且调用点写作 `ys = max(args.year_start, ds.year_start)` —— 这让 1990 成了**所有** by_year 数据集
> 无法突破的硬下界, 数据集自己声明的更早起点会被静默抬高。美股行情因此被截断在 1990。
>
> 修复: dataset 声明的 `year_start` 在用户未显式传 `--year-start` 时优先生效 (显式传参仍取 max,
> 保留主动收窄的意图)。`us_stock_quote_1d` 显式声明 `year_start = 1960`。
> 回归验证: 全库 66 个 by_year 数据集中仅此一个起点变化 (1990 → 1960), 其余 65 个不变。
>
> 1960 的依据是**实测**而非字典声明: 旧缓存 `us_eq_stock_quote_1d/` 下存有 1960-1989 逐年空 parquet,
> 证明当年以 `--year-start 1960` 探测过且普通股口径下无数据; 全类别口径下若 1990 前存在
> 优先股/ADR 行情, 从 1960 起扫才不会漏。

## 融资分红 (分类 160, 2 表全对接)

| 表名 | table_id | 中文名 | 关联字段 | 导出 key | 数据范围 |
|------|---------|--------|---------|---------|---------|
| US_Dividend | 2994 | 美股分红 | InnerCode | `us_stock_dividend` | 2015-03-26 至今 |
| US_IPOIssue | 2839 | 美股IPO发行与上市 | InnerCode | `us_stock_ipo` | 2006-07-11 至今 |

### US_Dividend 语义陷阱

`BonusType` (LB=2309): 80-特殊支付 / 490-股票股利(同一证券) / 680-正常现金股利 / 690-有选择权的股利。

> **`DividendPS` 的含义随 BonusType 切换**:
> - `BonusType = 490` → 每 **100 股** 证券的**送股股数**
> - 其余类型 → 每 **1 股** 的**现金股息**
>
> 直接对 DividendPS 求和计算股息率会把送股混进现金分红，必须先按 BonusType 分流。
> 派息币种 `DividendUnit` 非恒为美元 (1000=美元 / 1001=美分)，跨币种需换算。

## 公司行为 (分类 4065, 1 表)

| 表名 | table_id | 中文名 | 关联字段 | 导出 key | 数据范围 |
|------|---------|--------|---------|---------|---------|
| US_CapEvents | 2995 | 美股资本事件 | InnerCode | `us_stock_cap_events` | 2016-10-27 至今 |

`EventType` (LB=2264): 100-送红股 / 150-股票拆分或反向拆分。

关键字段: `ExDiviDate` (除权除息日) / `SharechangeRatioX` : `SharechangeRatioY` (股份变动比例 X:Y) /
**`AdjustmentFactor`** (聚源给出的调整因子) / `ExRightLastDayPrice` (除权前一日收盘价) / `ExRightsPrice` (除权价格)。

> **复杂事件**: 同一公司同日发生 ≥2 个资本事件时，`ComplexEventsComp` 记录组成数，
> 明细展开在 `ComplexEventsCategoryF/S` + `CompEveO*/CompEveS*` 系列列，
> 计算复权时不能只看 `SharechangeRatioX/Y` 主字段。
> **相关证券**: `RelatedAInnerCode / B / C` 指向分拆或换股涉及的其他证券。

## 行业板块 (分类 555, 2 表全对接 — 2026-09-04 接入)

| 表名 | table_id | 中文名 | 关联字段 | 导出 key | 更新频率 |
|------|---------|--------|---------|---------|---------|
| **US_ConceptComponent** | 897 | 美股概念板块划分 | InnerCode | `us_stock_concept` | 不定时 |
| US_ExgIndustry | 2861 | 美股公司行业划分 | **CompanyCode** | `us_stock_industry` | 日更新 |

### US_ConceptComponent — 概念板块 + **指数历史成分**

字段: `InnerCode / ConceptCode / InDate / OutDate / Flag / UpdateTime`

`ConceptCode` (CT_SystemConst **LB=1827**):

| DM | 含义 | DM | 含义 |
|---|---|---|---|
| 10 | 中概股 | **101** | **标普500指数** |
| 20 | 明星股 | **102** | **纳斯达克100指数** |
| 999 | 其他 | **103** | **道琼斯工业平均指数** |
| | | **104** | **罗素1000指数** |

`Flag` (LB=999): 1=是 / 2=否。`InDate` 生效日 + `OutDate` 取消日 → **成分进出历史完整**,
`OutDate IS NULL` 即当前仍在板块内。这是聚源美股库里唯一的指数成分来源 (见硬约束 4)。

导出 SQL 用 **LEFT JOIN US_SecuMain** —— 沿用 [[us_eq_stock_adj_quote_1d]] 的教训
(那张表实测 7.33% 的 innercode 不在主表, INNER JOIN 会静默丢行), innercode 从 `cc` 取。

### US_ExgIndustry — FactSet / SIC 行业分类

字段: `CompanyCode / InfoPublDate / Standard / Industry / IfExecuted / EffectiveDate /
CancelDate / FirstIndustryCode+Name / SecondIndustryCode+Name / InsertTime / UpdateTime`

- `Standard` (关联 CT_IndustryType.Standard): **35 = FactSet 行业分类 / 36 = 标准产业分类 (SIC)**
- `Industry` 关联 `CT_IndustryType.IndustryNum`; 一二级行业代码关联 `CT_IndustryType.IndustryCode` (需 Standard 相等)
- `IfExecuted` (LB=999): 1=是 / 2=否; 配 `EffectiveDate` / `CancelDate` 表达历史归属区间
- `InfoPublDate` 是信息发布日 (可作 PIT 锚点), `EffectiveDate` 是行业归属生效日 (业务日)

> **公司维度, 不 JOIN US_SecuMain** —— 关联键是 CompanyCode 而非 InnerCode。一个美股公司常有多只
> 证券 (BRK.A/BRK.B、优先股系列、ADR), JOIN 出证券会让每条行业记录成倍膨胀。与 `us_company_info`
> 的处理一致; 消费端用 [[us_eq_stock_basicinfo]] 的 companycode↔innercode 映射自行展开。

> ⚠️ 两个数据集**代码就绪、尚未导出**。鉴于 `us_stock_ipo` 有过"字典有表但实例 0 行、次日才回灌"
> 的先例, 全量导出前先跑 probe 确认:
> ```bash
> python3 gild_export.py --probe --only us_stock_concept us_stock_industry
> ```
> 重点看 ConceptCode 101-104 是否真有数据 (本表最有价值的部分)、两表主键唯一性、SIC 与 FactSet 的覆盖差异。

## 财务数据 (分类 158, 7 表全对接 — 2026-09-05 接入)

> 信息来源 **FactSet**, 字典声明**近 5 年**; 与 A 股 `PIT_*` / 港股 `HK_*` 是不同体系, 勿套用口径。

| 表名 | table_id | 中文名 | 结构 | 导出 key |
|------|---------|--------|------|---------|
| FS_USBalanceSheet | 2848 | 美股资产负债表 | 竖表 | `us_fin_bs` |
| FS_USIncomeState | 2851 | 美股利润分配表 | 竖表 | `us_fin_is` |
| FS_USCashFlowState | 2852 | 美股现金流量表 | 竖表 | `us_fin_cf` |
| FS_USMainData | 2849 | 报告期主要会计数据 | 竖表 | `us_fin_main` |
| FS_USDerivedData | 2850 | 衍生报表数据 | 竖表 + ServiceTypeCode | `us_fin_derived` |
| FS_USDIndiForValue | 2853 | 估值分析日指标 | 竖表, **日频** (字典称 2020 起) | `us_valuation_1d` |
| FS_USSectionInfo | 2854 | 主营业务构成 | 横表, 近5年年报 | `us_section_info` |
| **US_ItemCode** | 3268 | **财务科目中文对照表** | 字典 | `us_item_code` |

### ⚠️ 竖表结构 — 没有科目字典就是天书

四张报表 + 估值指标都是**竖表**: 一行一个科目, `ItemCode` + `DataValue`。
`ItemCode` 需关联 **`US_ItemCode`** 取中文释义。

> **该字典表在数据字典里标注「授权 ✗」** —— 导出可能因权限失败 (导出引擎对单数据集失败有捕获,
> 不阻断其余)。若确实无权限, 需联系聚源开通; 在此之前只能靠 `OriNameSubject` (科目原始英文名) 解读。
> probe 第 2 项专门查这个。

### 口径字段 (全表导出, 一律不裁剪且已入主键)

| 字段 | 含义 |
|---|---|
| `ReportType` (LB=1968) | 3-中期 / 5-年度 / **30-累计** / 31-季度 / 32-更正年度 / 34-更正累计 |
| `Mark` | 合并调整标志, 字典标注固定常量 **2-合并未调整** |
| `FiscalPeriodIndicator` | 仅当 `ReportType IN (3,30,31,34)` 有值; ReportType=3 时 1=上半年 2=下半年 |
| `FiscalYear` / `FiscalYearLength` | 财政年度 / 会计期长度 —— **美股财年常不等于自然年**, 跨公司对齐必须看这两列 |
| `CurrencyUnit` (LB=1068) | 决定量纲, **跨币种标的求和前必须换算** |
| `ServiceTypeCode` (仅 derived) | 业务类型口径, 同一科目多行 —— 已入主键 |

> ⚠️ 消费端必须按 `ReportType` 显式过滤 —— 全表导出后同一报告期存在年度/累计/季度多版本共存,
> 直接按 (innercode, enddate) 取数会拿到多行。

## 盈利预测 / 一致预期 (分类 557, 3 表全对接 — 2026-09-05 接入)

> 信息来源 **FactSet**, 日更新, **近 2 年历史 + 未来 3 年预测**。

| 表名 | table_id | 中文名 | 导出 key |
|------|---------|--------|---------|
| US_EX_DataStock | 2835 | 美股盈利预测统计 | `us_forecast_stat` |
| US_EX_Stock | 2834 | 美股分析师评级 | `us_analyst_rating` |
| US_EX_TargetPrice | 2833 | 美股目标价 | `us_target_price` |

**盈利预测统计** `US_EX_DataStock` 的口径四维 (全部入主键):

| 字段 | 取值 |
|---|---|
| `IndicatorType` (LB=2260) | 1-每股现金流 / 2-每股红利 / **3-每股收益** / 4-合并EPS / 5-母公司EPS / **6-营业收入** / 7-合并营收 / 8-母公司营收 |
| `ForecastYearType` (LB=2075) | 4-季报 / 5-半年报 / **6-年报** |
| `ForecastYear` | 预测报告期 |
| `TimeSpan` | 1-预测最近一次定报 / 2-预测下一次定报 (**随时间动态更新**) |

统计值: `ForcastValueMean` / `Med` / `Min` / `Max` / **`StdDev` (分歧度)** / `ForcastNum` (机构数) /
`ForcastValueUpNum` · `DownNum` (**上下修正数量**, 可直接做预期修正因子)。

**评级** `US_EX_Stock`: 买入/增持/中性/减持/卖出各档机构数 + `RatingNum` 总数 +
`StandardScore` 评级标准分 + `NoRatingOrg` 未予评级数。

**目标价** `US_EX_TargetPrice`: 均值/中位/最高/最低/标准差 + 机构数 + 上下修正数量;
`CurrencyCode` (LB=1068) 必看 —— **目标价可能非美元计价**。

> ⚠️ **`StatPeriod` 固定 100 天**, 而 A 股 `analyst_rating` / `analyst_target_price` 是 **90 天**。
> 两者口径不同, **不可直接横向比较或合并**。
>
> ⚠️ `CurrencyUnit`: 1=万 / 2=原始 / 12=百万 —— 是**乘数**, 消费时必须还原量纲。

> 11 个数据集 (含科目字典) **代码与注册就绪, 数据尚未搬运**。全量前先 probe:
> ```bash
> python3 gild_export.py --probe --only us_fin_bs
> ```
> 一次查全 10 张表的行数/证券数/时间覆盖 + 科目字典权限 + 竖表主键唯一性 + 预测口径分布,
> 据此校正各数据集的 `year_start` (现为保守值 2010 / 2018, 空年会被跳过但仍有扫描成本)。

## 股东股本 (分类 556, 3 表; US_ShareStru 已注册 — 2026-09-06, 数据未搬运)

| 表名 | table_id | 中文名 | 关联字段 | 导出 key | 数据范围 | 状态 |
|------|---------|--------|---------|---------|---------|------|
| **US_ShareStru** | 2840 | 美股股本结构变动 | InnerCode / CompanyCode | `us_share_stru` | **2011-05-13 至今**, 日更新 | 注册 + probe 就绪, **DDL 已核 (主键定)**, 待远端 `--probe` 后全量 |
| US_MainSHList | 2837 | 美股股东名单 | InnerCode | — | 2018 至今 | 未对接 |
| US_CompanyOwnership | 3151 | 美股公司股东持股 (Top10) | CompanyCode | — | 仅当前最新 | 未对接 |

### US_ShareStru — 聚源美股库唯一的自由流通股本来源

字段 (11): `ID / InnerCode / CompanyCode / EndDate / CompTotalShare (公司总股本, 含不同市场与证券种类) /
CompInsidHldShare (其中: 内部人持股) / CompFreeFloat (其中: 自由流通股本) / SecuTotalShare (本证券股本) /
InsertTime / UpdateTime / JSID`。信息来源: 交易所。

- **公司维度 vs 证券维度**: 总股本与自由流通给在 CompanyCode 维度 (BRK.A/BRK.B 共用一个 CompTotalShare),
  证券股本 SecuTotalShare 才是本证券的。算 "自由流通市值" 时分母口径需消费端定: 公司级 FreeFloat × 该证券价格
  只对单一普通股类别的公司严格成立。
- **起点 2011-05-13**: 2005–2011-04 无自由流通数据, 这段只能退回 `US_DailyQuote.ShareOST` (总股本) 或
  `MarketCap` (总市值)。
- 用途 (2026-09-06 立项): us_abcm 流动性池 —— 自由流通市值 × 换手率 Top-N 作训练/交易 universe。
- **DDL (用户 2026-09-06 提供, schema `GILD`)**: 11 列与字典一致; `INNERCODE / COMPANYCODE / ENDDATE / INSERTTIME /
  UPDATETIME` NOT NULL, 四个股本列可空; 三个唯一索引 `IX_US_SHARESTRU (INNERCODE, ENDDATE)` / `IX_US_SHARESTRU_ID (ID)` /
  `IX_US_SHARESTRU_JSID (JSID)` → **业务主键 (innercode, enddate) 由索引保证**, `merge_key` 据此定, 不再实测。
- probe (`python3 gild_export.py --probe --only us_share_stru`) 五项: 逐年覆盖与孤儿 / 每证券每年记录数 (披露节奏) /
  自由流通比例分位与越界 / 主板普通股逐年有值证券数 / AAPL 样本。结果回填本节后全量导出 (by_year on EndDate)。

## 未对接板块 (后续按需)

| 分类 ID | 板块 | 代表表 | 备注 |
|---|---|---|---|
| 556 (其余 2 表) | 美股股东股本 | US_MainSHList (股东名单, 2018 起) / US_CompanyOwnership (Top10 股东, 仅当前) | US_ShareStru 已注册见上节; 股东明细两表未对接 |
| 4065 | 美股并购重组 | US_MergerAcquisition / US_MergersAcquiProce / US_MergersAcquiAlt | 与 US_CapEvents 同组, 未对接 |
| 161 / 162 / 558 | 公告资讯 / 人力资源 / 公司会议 | US_NotTextAnnouncement / US_AnnClassifi 等 | 文本类, 体量大 |

## 导出与本地路径

| 导出 key | 本地缓存路径 | 类型 | 增量水位列 |
|---|---|---|---|
| us_share_stru | `.data/raw/gild/us_eq_stock_share_stru/{year}.parquet` | by_year (EndDate) | ss.UpdateTime (注册就绪, 未搬运) |
| us_stock_basic | `.data/raw/gild/us_eq_stock_basicinfo/all.parquet` | snapshot | sm.UpdateTime |
| us_company_info | `.data/raw/gild/us_eq_company_info/all.parquet` | snapshot | ci.UpdateTime |
| us_stock_marking | `.data/raw/gild/us_eq_stock_marking/all.parquet` | snapshot | mk.UpdateTime |
| us_stock_adr_ratio | `.data/raw/gild/us_eq_stock_adr_ratio/all.parquet` | snapshot | ar.UpdateTime |
| us_stock_secu_changes | `.data/raw/gild/us_eq_stock_secu_changes/all.parquet` | snapshot | sc.UpdateTime |
| us_company_changes | `.data/raw/gild/us_eq_company_changes/all.parquet` | snapshot | cc.UpdateTime |
| us_stock_code_rel | `.data/raw/gild/us_eq_stock_code_rel/all.parquet` | snapshot | cr.UpdateTime |
| us_stock_quote_1d | `.data/raw/gild/us_eq_stock_quote_1d/{year}.parquet` | by_year | q.TradingDay |
| us_stock_adj_quote_1d | `.data/raw/gild/us_eq_stock_adj_quote_1d/{year}.parquet` | by_year | **aq.UpdateTime** (复权价回溯重算) |
| us_stock_concept | `.data/raw/gild/us_eq_stock_concept/all.parquet` | snapshot | cc.UpdateTime |
| us_stock_industry | `.data/raw/gild/us_eq_stock_industry/all.parquet` | snapshot | ei.UpdateTime |

> `us_eq_stock_adj_quote_1d` 与 `us_eq_stock_ipo` 于 2026-09-04 落地, 各自 raw README 已建;
> `us_eq_stock_concept` / `us_eq_stock_industry` 代码与注册就绪, 数据待搬运。
| us_stock_dividend | `.data/raw/gild/us_eq_stock_dividend/all.parquet` | snapshot | dv.UpdateTime |
| us_stock_ipo | `.data/raw/gild/us_eq_stock_ipo/all.parquet` | snapshot | ip.UpdateTime |
| us_stock_cap_events | `.data/raw/gild/us_eq_stock_cap_events/all.parquet` | snapshot | ce.UpdateTime |

全部 25 个数据集已注册进状态库 `raw_registry` (前缀 `gild_us_eq_*`)。

## 变更记录

| 日期 | 变更 |
|---|---|
| 2026-09-06 | 字典钻取分类 556 (3 表); 注册 `us_share_stru` (US_ShareStru, 自由流通股本, 2011-05-13 起) + 五项 probe, 用户提供 DDL 定主键 (INNERCODE, ENDDATE), 数据未搬运; 立项动机: us_abcm 流动性池 (自由流通市值 × 换手率) |
| 2026-09-03 | 建档。基本资料 7 表 + 行情交易 1 表 + 融资分红 2 表 + 公司行为 1 表全量对接; `us_stock_basic` 去掉 SecuCategory 过滤改全类别并补 ChiSpelling/ListedSector 解码/时间戳; `us_stock_quote_1d` 去掉 SecuCategory=74 过滤改全类别并补 innercode/secucategory/avgprice/changeof/epsttm/shareost 六列 (**口径变更, 需全量重导**) |
| 2026-09-03 | 修复全局 `YEAR_START=1990` 对 by_year 起点的硬下界效应 (引擎语义: 用户未传 `--year-start` 时以 dataset 声明为准); `us_stock_quote_1d` 显式声明 `year_start=1960`, 行情不再被截断在 1990 |
| 2026-09-03 | 首次导入落地: 7/11 数据集有数据 (行情 3435 万行补齐 2019-2025 缺口), 4 个实例无数据; 校正 dividend / cap_events 两处窄主键; 补 5 个新数据集 raw README + FIELD_INDEX |
| 2026-09-04 | 首轮 probe: 表可读; 列名实为 `REHABILITYPE` (源表少一个 T, 按常规拼写 ORA-00904, 已修); 复权类型解出 `CT_SystemConst` LB=2311 (1前/2后/3不复权) |
| 2026-09-06 | **移除 year_start 概念** (用户裁定): 美股财务曾按字典"近5年"猜 2010 而实际 1980 起, 静默砍 30 年; 四个 export 脚本 (gild/gogoal/mkt/wind) 全局常量+数据集声明+CLI 参数全删, 起点改由 `_probe_min_year()` 库实测, 探测失败即跳过报错 |
| 2026-09-05 | 接入财务数据 (158) 7 表 + 科目字典 US_ItemCode + 盈利预测 (557) 3 表, 共 11 个数据集: 四张竖表报表 + 衍生 + 估值日指标 + 主营构成 + 盈利预测统计/评级/目标价; 全部按全表导出铁律不裁口径维度、LEFT JOIN 主表、配 chunksize 流式; 美股对接表数 14 → 25 |
| 2026-09-04 | 接入行业板块分组 (555) 2 表: `us_stock_concept` (US_ConceptComponent) + `us_stock_industry` (US_ExgIndustry, FactSet/SIC 两级, 公司维度不 JOIN 主表); **查证美股指数成分不在 LC_IndexComponent 而在概念板块表** (ConceptCode 101-104 = 标普500/纳指100/道指/罗素1000, 含 InDate/OutDate 进出历史), 新增硬约束第 4 条 |
| 2026-09-04 | **落地验收通过**: 70,245,140 行与 manifest 逐位一致 / 主键 0 重复 / 前后复权各 35,122,570 / 孤儿 5,149,986 (7.33%); 扩样本证实 type=2 因子噪声是 type=1 的 7.9 倍; 查明孤儿是 `US_SecuMain` 覆盖缺口 (399 只 2026 年仍在交易) 而非退市清理, 并发现未复权行情可能同样受 INNER JOIN 影响 (已加 probe 待确认); 同批 `us_stock_ipo` 从 0 行回灌为 3,774 行; 两个数据集 raw README + FIELD_INDEX + raw_registry 已建 |
| 2026-09-04 | 复权语义实证: 公式解出 `f(t)=∏(1-d_s/P_{s-1})×1/累计拆股比`; 用本地分红表核验 AAPL 24 次除息累乘 0.969138 与实测前复权因子**逐位相同**, 证实含拆股+现金分红, 收益率意义上为税前全收益; 发现 type=2 后复权因子逐日漂移 0.05~0.24% 且 open/close 不一致 (日频禁用) 与 type=1 价格水平非 PIT 安全两条使用限制 |
| 2026-09-04 | 次轮 probe 全通: 7024 万行 / 25,777 只 / **1980-07-28~2026-09-02** (**推翻"2015 年前美股复权做不了"**); 实存类型只有 1/2; AAPL 拆股窗口证实 1=前复权锚最新日、2=后复权锚上市首日; 发现 7.3% 孤儿 innercode → SQL 改 LEFT JOIN 且 innercode 改从 aq 取; year_start 1990→1980; 口径定为两种全导 |
| 2026-09-04 | 接入 `us_stock_adj_quote_1d` (US_AdjustedDailyQuote, **字典未收录**, DDL 由用户提供): 行情交易板块 1 表→2 表; 更正硬约束第 3 条"没有复权因子表"的结论; 增量水位用 UpdateTime 而非 TradingDay; 新增 `gild_export.py --probe` 口径探测能力 (结果直接打印终端, 免一轮邮件搬运), 复权类型取值域 / 时间覆盖 / 体积三项待 probe 实测 |
