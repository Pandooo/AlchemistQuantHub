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

# cn_fi_ccdc_index — 中债登 (CCDC) 债券指数行情

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

中央国债登记结算公司 (CCDC) 发布的全系列中债指数日值, 覆盖中债-新综合/总指数/国债/金融债/固浮利率/各久期细分 (CBA 系列)。含财富/全价/净价/指数收盘/到期收益率/久期/市值等多估值面板。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | `Bond_ChinaBondIndexQuote` (table_id=823) + `Bond_IndexBasicInfo` (table_id=827) |
| 导出脚本 | gild_export.py (key=ccdc_bond_index, SQL `_sql_ccdc_bond_index`) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 中债 CBA 全系列 (~700+ 个指数) |
| 时间 | 2002-01 至今, 按年分区 (1990-2001 为空占位) |
| 频率 | 日频 (T 日盘后) |

## 3. 数据组织形式

**OTTV** — 一个指数 × 一个交易日 → 多估值横向展开 (财富/全价/净价/指数收盘 × {当日, 前日, 涨跌幅} + YTM + 久期 + 市值)。

## 4. 主键与唯一性

业务主键: `(secu_code, trading_day)` — 一个指数一日一行。

## 5. 注意事项

1. `close_price` = 财富指数 (含利息再投资), `dirty_price_index` = 全价指数, `net_price_index` = 净价指数 — 三者含义不同
2. `total_mv` 是**上日**总市值, 单位**百万元**
3. `duration` 是市值法 (Duration1); `ytm` 是现金流法 — 与未导出的 Duration2/YTMByMarketValue 算法不同
4. 早期 (2002) 净价/全价字段 notna 仅 ~62%, 2008 后 >99.7%
5. 凸性/基点价值/待偿期限/派息率/现券结算量等风险字段均未导出
6. SQL 用 `bi.SecuCode LIKE 'CBA%'`, 仅含中债 CBA 系列

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 2024 年行数 | 178,712 |
| 列数 | 16 |
| 指数数 (2024) | 712 |

## 5. 字段表 (官方 ↔ 本地)

**官方 `Bond_ChinaBondIndexQuote` 30 列, 本地导出 14 列 + 来自 `Bond_IndexBasicInfo` 2 列 = 共 16 列.**

| 列名 (官方) | 列名 (本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `bi.SecuCode` | `secu_code` | varchar2(30) | 是 | 指数代码 | 来自 Bond_IndexBasicInfo, 形如 `CBA00101` | ✅ |
| `bi.ChiName` | `chi_name` | varchar2(200) | 是 | 指数名称 | 来自 Bond_IndexBasicInfo | ✅ |
| `q.TradingDay` | `trading_day` | date | 否 | 交易日期 | 主键 | ✅ |
| `q.ClosePrice` | `close_price` | number(19,4) | 是 | 财富指数 | **[注3]** 以债券全价计算, 考虑付息日利息再投资 (付息时利息再投资计入指数) | ✅ |
| `q.PrevClosePrice` | `prev_close` | number(19,4) | 是 | 前日财富指数值 | 与 `close_price` 配对 | ✅ |
| `q.ChangePCT` | `change_pct` | number(18,6) | 是 | 财富指数涨跌幅(%) | 与 `close_price` 配对 | ✅ |
| `q.NetPriceIndex` | `net_price_index` | number(19,4) | 是 | 净价指数 | **[注5]** 以债券净价计算, 不考虑应计利息和利息再投资 | ✅ |
| `q.PreNetPriceIndex` | `pre_net_price_index` | number(19,4) | 是 | 前日净价指数值 | 与 `net_price_index` 配对 | ✅ |
| `q.NetPriceIndexChangePCT` | `net_price_change_pct` | number(10,4) | 是 | 净价指数涨跌幅(%) | | ✅ |
| `q.DirtyPriceIndex` | `dirty_price_index` | number(19,4) | 是 | 全价指数 | **[注4]** 以债券全价计算, 债券付息后利息不再计入指数 | ✅ |
| `q.IndexClosePrice` | `index_close_price` | number(19,4) | 是 | 指数收盘价 | CCDC 官方主指数收盘价 | ✅ |
| `q.IndexPrevClosePrice` | `index_prev_close` | number(19,4) | 是 | 指数昨收盘 | | ✅ |
| `q.IndexChangePCT` | `index_change_pct` | number(19,4) | 是 | 指数涨跌幅(%) | 与 `index_close_price` 配对 | ✅ |
| `q.YTM` | `ytm` | number(10,4) | 是 | 平均现金流法到期收益率(%) | 单位: % | ✅ |
| `q.Duration1` | `duration` | number(10,4) | 是 | 平均市值法久期 | 单位: 年 | ✅ |
| `q.TotalMarketValue` | `total_mv` | number(18,6) | 是 | 指数总市值(百万元) | **[注6]** 为指数**上日**总市值, 单位**百万元** | ✅ |
| `q.ID` | — | number(19) | 否 | ID | 主键 ID | ❌ |
| `q.InnerCode` | — | number(10) | 否 | 指数内部编码 | **[注1]** 与 Bond_IndexBasicInfo.IndexCode 关联 (本地 JOIN 用, 不落字段) | ❌ (JOIN 键) |
| `q.IndexType` | — | number(10) | 否 | 债券指数类型 | **[注2]** 与 CT_SystemConst (LB=1180) 关联, 100=总值/101=1-3年/106=1-10年/110=10年以上/… 完整 44 项见字典 | ❌ |
| `q.Duration2` | — | number(10,4) | 是 | 平均现金流法久期 | 与本地 `duration` (Duration1, 市值法) 不同算法 | ❌ |
| `q.Convexity1` | — | number(10,4) | 是 | 平均市值法凸性 | | ❌ |
| `q.Convexity2` | — | number(10,4) | 是 | 平均现金流法凸性 | | ❌ |
| `q.YTMByMarketValue` | — | number(10,4) | 是 | 平均市值法到期收益率(%) | 与本地 `ytm` (现金流法) 不同算法 | ❌ |
| `q.AvgBasicPointValue` | — | number(10,4) | 是 | 平均市值法基点价值 | DV01/BPV | ❌ |
| `q.TTM` | — | number(10,4) | 是 | 平均市值法待偿期限(年) | | ❌ |
| `q.InterestPaymentRate` | — | number(10,4) | 是 | 平均市值法派息率(%) | | ❌ |
| `q.SpotSettVol` | — | number(18,6) | 是 | 现券结算量(百万元) | | ❌ |
| `q.PreDirtyPriceIndex` | — | number(19,4) | 是 | 前日全价指数值 | 与 `dirty_price_index` 配对 | ❌ |
| `q.DirtyPriceIndexChangePCT` | — | number(10,4) | 是 | 全价指数涨跌幅(%) | | ❌ |
| `q.MainCode` | — | number(10) | 是 | 主指数内部编码 | 子指数→主指数映射 | ❌ |
| `q.UpdateTime` | — | date | 否 | 更新时间 | | ❌ |
| `q.JSID` | — | number(19) | 否 | JSID | | ❌ |

### 字段备注 (官方原文)

- **[注1] InnerCode**: 与"债券指数概况 (Bond_IndexBasicInfo)"中的"指数内部代码 (IndexCode)"关联, 得到指数的代码、简称等
- **[注2] IndexType**: 与 (CT_SystemConst) 表中的 DM 字段关联, 令 LB = 1180, 得到债券指数类型的具体描述: 100-总值, 101-1-3年, 102-0.25-3年, 103-3-5年, 104-3-7年, 105-5-7年, 106-1-10年, 107-7-10年, 108-0.25-1年, 109-0.25-5年, 110-10年以上, 111-1年以下, 112-7天以上, 113-0.25-7年, 114-0.25-10年, 115-1-5年, 116-1-7年, 117-3-10年, 118-5-10年, 119-0.25-1.5年, 120-1-1.5年, 121-1.5-3年, 122-1.5-5年, 123-1.5-7年, 124-1.5-10年, 125-0-3年, 126-0-4年, 127-0-5年, 128-0-3个月, 129-3-6个月, 130-6-9个月, 131-9-12个月, 132-0-6个月, 133-6-12个月, 134-4年以上, 135-5年以上, 136-0-2年, 137-2年, 138-3年, 139-7-20年, 140-0-7年, 141-0-10年, 142-5年, 143-3个月以上
- **[注3] ClosePrice (财富指数)**: 财富指数是以债券全价计算的指数值, 考虑了付息日利息再投资因素, 在样本券付息时利息再投资计入指数之中
- **[注4] DirtyPriceIndex (全价指数)**: 以债券全价计算的指数值, 债券付息后利息不再计入指数之中
- **[注5] NetPriceIndex (净价指数)**: 以债券净价计算的指数值, 不考虑应计利息和利息再投资
- **[注6] TotalMarketValue (指数总市值, 百万元)**: 为指数**上日**总市值 (注意: 不是当日!)

> **重要语义辨析** — 三类指数在本地的对应关系:
> | 业务概念 | 官方列 | 本地列 | 计算口径 |
> |---|---|---|---|
> | 财富指数 (Wealth Index, 含利息再投资) | ClosePrice | `close_price` | 全价计价 + 付息再投资 |
> | 全价指数 (Dirty Price Index) | DirtyPriceIndex | `dirty_price_index` | 全价计价, 付息后利息不再计入 |
> | 净价指数 (Net Price Index) | NetPriceIndex | `net_price_index` | 净价计价, 不考虑应计利息 |
> | 指数收盘价 (CCDC 主指数收盘) | IndexClosePrice | `index_close_price` | CCDC 官方主指数 |
