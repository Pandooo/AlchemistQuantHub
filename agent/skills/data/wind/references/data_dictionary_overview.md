# Wind 金融终端数据字典总览

> 数据字典来源: `.platform/Wind数据字典/` (PDF/XLSX 原始版, 覆盖更全) + `.platform/Wind数据字典md-csv/` (MD/CSV 转换版, 回退补位)
> 落地数据库: Oracle 11.x

## 编码体系

Wind 使用 **WindCode** 作为全局主键，格式为 `{证券代码}.{交易所}`，已经是可读代码。

### 核心编码

| 编码字段 | 含义 | 格式 | 说明 |
|---------|------|------|------|
| **S_INFO_WINDCODE** | Wind 代码 | 600519.SH | 证券代码 + 交易所后缀，全局唯一 |
| **S_INFO_CODE** | 交易代码 | 600519 | 纯数字交易所代码 |
| **S_INFO_COMPCODE** | 公司 ID | (内部编码) | 公司级唯一，部分表用此字段代替 WindCode |
| **COMP_ID** | 公司 ID | (内部编码) | 同 S_INFO_COMPCODE，出现在不同表中 |
| **SEC_ID** | 证券 ID | (内部编码) | 内部标识，**不导出** |

### 交易所后缀

| 后缀 | 交易所 |
|------|--------|
| .SH | 上海证券交易所 |
| .SZ | 深圳证券交易所 |
| .BJ | 北京证券交易所 |
| .HK | 香港联合交易所 |
| .OF | 场外基金 |
| .OC | 新三板 (OTC) |

**与聚源的关键区别**:
- 聚源使用 InnerCode/CompanyCode 内部编码，必须 JOIN SecuMain 才能获得可读代码
- Wind 的 `S_INFO_WINDCODE` 直接可读，**无需任何 JOIN 操作**

## 字段前缀约定

Wind 字段名使用 UPPER_SNAKE_CASE，通过前缀标识数据域：

| 前缀 | 数据域 | 典型字段 |
|------|--------|---------|
| `S_INFO_*` | 基础信息 | S_INFO_WINDCODE, S_INFO_NAME, S_INFO_LISTDATE |
| `S_DQ_*` | 日行情 (Daily Quote) | S_DQ_OPEN, S_DQ_CLOSE, S_DQ_VOLUME |
| `S_FA_*` | 财务分析指标 | S_FA_EPS, S_FA_ROE, S_FA_YOYEBT |
| `S_EST_*` | 一致预测统计 | S_EST_AVGCPS, S_EST_MEDIANBPS |
| `F_INFO_*` | 基金基础信息 | F_INFO_WINDCODE, F_INFO_NAME, F_INFO_SETUPDATE |
| `F_NAV_*` | 基金净值 | F_NAV_UNIT, F_NAV_ACCUMULATED, F_NAV_ADJFACTOR |
| `F_PRT_*` | 基金持仓 | F_PRT_STKVALUE, F_PRT_STKQUANTITY |
| `B_DQ_*` | 债券行情/净价 | B_DQ_OPEN, B_DQ_HIGH, B_DQ_AMOUNT |
| `B_ANAL_*` | 债券估值/分析 | B_ANAL_NET_CNBD, B_ANAL_YIELD_CNBD, B_ANAL_MODIDURA_CNBD |
| `CB_ANAL_*` | 可转债衍生分析 | CB_ANAL_YTM, CB_ANAL_CONVVALUE, CB_ANAL_CONVPREMIUMRATIO |

## 日期格式

Wind 日期字段统一使用 **VARCHAR2(8)** 存储，格式为 `"YYYYMMDD"`（如 `"20260101"`），**不是** Oracle DATE 类型。

导出时需转换为 datetime:
```python
pd.to_datetime(df['trade_dt'], format='%Y%m%d', errors='coerce')
```

常见日期字段:
- `TRADE_DT` — 交易日期
- `ANN_DT` — 公告日期（首次披露日期）
- `REPORT_PERIOD` — 报告期
- `EST_DT` — 预测日期
- `EST_REPORT_DT` — 预测报告期
- `S_INFO_LISTDATE` — 上市日期
- `S_INFO_DELISTDATE` — 退市日期
- `CHANGE_DT` — 变动日期
- `ENTRY_DT` / `REMOVE_DT` — 进入/退出日期
- `S_CON_INDATE` / `S_CON_OUTDATE` — 成分纳入/退出日期
- `PRICE_DATE` — 基金净值日期
- `TRADE_DAYS` — 交易日历日期

## 枚举/常量

### STATEMENT_TYPE（报表类型）

| 值 | 含义 | 说明 |
|----|------|------|
| 408001000 | 合并报表 | 最常用 |
| 408002000 | 母公司报表 | |
| 408003000 | 合并报表(更正前) | |
| 408004000 | 合并报表(调整后) | 会计准则变更后的调整 |
| 408005000 | 合并报表(调整前) | |

### CONSEN_DATA_CYCLE_TYP（一致预测综合值周期类型）

| 值 | 含义 |
|----|------|
| 263001000 | 30 天 |
| 263002000 | 90 天 |
| 263003000 | 180 天 |
| 263004000 | 大事后 180 天 |

### S_PROFITNOTICE_STYLE（业绩预告类型）

| 值 | 含义 |
|----|------|
| 454001000 | 不确定 |
| 454002000 | 略减 |
| 454003000 | 略增 |
| 454004000 | 扭亏 |
| 454005000 | 其他 |
| 454006000 | 首亏 |
| 454007000 | 续亏 |
| 454008000 | 续盈 |
| 454009000 | 预减 |
| 454010000 | 预增 |
| 454011000 | 持平 |

### IS_SHSC（沪股通/深股通范围）

| 值 | 含义 |
|----|------|
| 0 | 否 |
| 1 | 沪股通 |
| 2 | 深股通 |

## 表分类

PDF 数据字典当前覆盖以下类别:

| 类别 | 前缀 | 表数量 | 核心表 |
|------|------|--------|--------|
| A 股 | `AShare*` | 41 | AShareDescription, AShareEODPrices, AShareBalanceSheet, AShareFinancialIndicator |
| 指数 | `AIndex*` | 8 | AIndexDescription, AIndexEODPrices, AIndexMembers, AIndexHS300FreeWeight |
| 公募基金/场内基金 | `ChinaMutualFund*`, `China*Fund*`, `CFund*`, `LOF*` | 18 | ChinaMutualFundDescription, ChinaMutualFundNAV, ChinaMutualFundStockPortfolio |
| 货基指数/基金指数 | `CMF*`, `ChinaMF*`, `ChinaMFM*` | 6 | CMFIndexDescription, CMFIndexEOD, ChinaMFPerformance |
| 债券 | `CBond*`, `CCBond*` | 5 | CBondPricesNet, CBondAnalysisCNBD1, CCBondValuation |
| 港股 | `HK*` | 3 | HKShareDescription, HKEXCalendar, HKStockWindIndustriesMembers |
| CDR | `CDR*` | 1 | CDREODPrices |
| 其他辅助代码表 | `IndexContrast*` | 1 | IndexContrastSector |

建议阅读顺序：

1. A 股 / 基金 / 指数高频问题先查 `tables_stock*.md`、`tables_fund.md`、`tables_index.md`
2. 债券问题优先查 `tables_bond.md`
3. 港股问题优先查 `tables_hk.md`
4. CDR、辅助代码表以及尚未汇总的细分表，再回到底层字典核对

## 不导出字段

以下字段为 Wind 内部维护用，导出时应排除:

| 字段 | 说明 |
|------|------|
| `OBJECT_ID` | 内部行标识 |
| `OPDATE` | 操作日期（数据维护） |
| `OPMODE` | 操作模式（数据维护） |
| `SEC_ID` | 内部证券 ID |

## 数据字典 PDF 结构

每个 PDF 包含两部分:

1. **简介区** — 元数据表:
   - 所属数据库、所属模块、国家地区、数据范围
   - 历史长度、数据披露频率、数据传输频率/时间
   - 年更新记录数、数据包大小/年

2. **数据字典区**:
   - 业务主键（一行文字）
   - 字段表: 序号 / 字段中文名 / 字段名 / 字段类型 / 枚举外部引用 / 有值率 / 释义

浏览工具: `skills/wind/scripts/browse_winddict.py`
