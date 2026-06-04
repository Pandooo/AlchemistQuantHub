---
matrix_schema:
  ann_date_col: trade_date
  biz_date_col: trade_date
  symbol_col: contract_code
  form: OTV
  field_roles:
    ann_date: trade_date
    biz_date: trade_date
    symbol: contract_code
---

# cn_cm_fut_quote_1d — 商品期货全合约日行情

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

国内五大商品期货交易所全合约日级行情: OHLC/结算价/成交量/持仓量/主力标记, 按年分区.

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | Fut_DailyQuote (table_id=667) |
| 导出脚本 | gild_export.py (key=cm_fut_quote_1d) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | SHFE/INE/DCE/CZCE/GFEX, ReportPeriod=5 (日), ReportArea=6403, AdjustMark=2 (不复权) |
| 时间 | 1995 年至今 (铜/铝最早上市) |
| 频率 | 日频 (按年分区) |

## 3. 数据组织形式

**OTV (Object x Time x Value)** — Object=contract_inner_code (合约), Time=trade_date. 同品种多个交割月合约同时存在, main_contract_mark=1 过滤主力.

## 4. 主键与唯一性

业务主键: `(trade_date, contract_inner_code)` — 实测零重复. 不要用 (trade_date, contract_code) 作主键.

## 5. 注意事项

1. 大商所 2020-01-01 口径切换: volume/open_interest/oi_change/turnover 由双边改为单边
2. main_contract_mark 与 continuum_mark 在换月前后可能不一致 (~0.7% 差异)
3. ContractName 存的是品种名非合约代码, 本地已改名 variety_name; 合约代码走 contract_code
4. 期货回测优先用结算价 settle (避免收盘价末笔噪音)
5. 1995 年早期数据稀疏

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 数百万 (全年度合计) |
| 列数 | 20 |
| 分区文件数 | 32 (1995-2026) |
| 交易所数 | 5 |

## 字段定义

总计 20 列, 全部来自 `Fut_DailyQuote` + JOIN. 列名(本地)是落库后的字段名, 列名(官方)是聚源原表字段名.

### 维度 (8 列)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|-----------|-----------|------|-----|-------|------|---------|
| EndDate | trade_date | date | 否 | 交易日期 | Fut_DailyQuote.EndDate, 改名为 trade_date | 是 |
| ContractCode (Fut_ContractMain) | contract_code | str | 是 | 合约代码 | 来自 Fut_ContractMain.ContractCode (varchar2(10)), 通过 InnerCode JOIN. 形如 RB2501 / MA505 | 是 |
| ContractName | variety_name | str | 是 | 品种名称 | Fut_DailyQuote.ContractName (varchar2(100)), 实际存品种名 (如"螺纹钢"), 不是合约代码 | 是 |
| InnerCode | contract_inner_code | int | 是 | 合约内部编码 | [注1] 与 Fut_ContractMain.ContractInnerCode 关联得到合约基础信息. 永久唯一编号 | 是 |
| Exchange | exchange_code | int | 是 | 交易所代码 | [注5] 与 CT_SystemConst.DM (LB=1324) 关联. 本地仅保留 10/11/13/15/17 | 是 |
| (CT_SystemConst.MS) | exchange_name | str | 是 | 交易所名称 | JOIN CT_SystemConst (LB=1324) 取中文描述 (上海期货交易所/大连商品交易所...) | 是 |
| OptionCode | product_code | int | 是 | 品种代码 | [注6] 与 CT_Product.ProductCode 关联 (ProductCategory=326). 关联 cn_cm_fut_variety | 是 |
| (CT_Product.ProductName) | product_name | str | 是 | 品种名 | JOIN CT_Product 取 ProductName (螺纹钢/甲醇/...) | 是 |

### 标记 (2 列)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|-----------|-----------|------|-----|-------|------|---------|
| ContinuumMark | continuum_mark | float | 是 | 连续标志 | [注8] 固定常量: 1=是. ContinuumMark=1 取交割日期离当下最近的合约 | 是 |
| MainContractMark | main_contract_mark | float | 是 | 主力标志 | [注9] 固定常量: 1=是. 同日同所同品种持仓量最大→成交量最大→交割日最近 三级判定 | 是 |

### 价格 (6 列)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|-----------|-----------|------|-----|-------|------|---------|
| PrevSettlePrice | prev_settle | float | 是 | 前结算价 | number(19,4) | 是 |
| OpenPrice | open | float | 是 | 开盘价 | number(19,4) | 是 |
| HighPrice | high | float | 是 | 最高价 | number(19,4) | 是 |
| LowPrice | low | float | 是 | 最低价 | number(19,4) | 是 |
| ClosePrice | close | float | 是 | 收盘价 | number(19,4) | 是 |
| SettlePrice | settle | float | 是 | 结算价 | number(19,4). 期货策略回测优先使用结算价（避免收盘价"末笔噪音"） | 是 |

### 成交 (4 列)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|-----------|-----------|------|-----|-------|------|---------|
| Volume | volume | float | 是 | 成交量(手) | [注10] 大商所 2020-01-01 起单边统计, 之前双边统计 | 是 |
| OpenInterest | open_interest | float | 是 | 持仓量(手) | [注11] 大商所 2020-01-01 起单边统计, 之前双边统计 | 是 |
| OpenInterestChange | oi_change | float | 是 | 持仓量变化(手) | [注12] 大商所 2020-01-01 起单边统计, 之前双边统计 | 是 |
| Turnover | turnover | float | 是 | 成交额(元) | [注13] 大商所 2020-01-01 起单边统计, 之前双边统计 | 是 |

### 未导出字段 (Fut_DailyQuote 原表存在, 本地未保留)

| 列名(官方) | 类型 | 中文名 | 不导出原因 |
|-----------|------|-------|----------|
| ID | number(19) | 主键 ID | 仅 DB 行主键, 无业务含义 |
| ReportPeriod | number(10) | 数据统计期间 | 固定 = 5 (日), WHERE 已过滤 |
| ReportArea | number(10) | 统计区域类别 | 固定 = 6403 (按交易所品种合约), WHERE 已过滤 |
| AdjustMark | number(10) | 调整标志 | 固定 = 2 (不复权), WHERE 已过滤 |
| Term | varchar2(100) | 期限描述 | 可由 SettlementYear/SettlementMonth 推导 |
| SettlementYear | varchar2(4) | 交割年 | 在 Fut_ContractMain.DeliveryYear 已有 |
| SettlementMonth | varchar2(2) | 交割月 | 在 Fut_ContractMain.DeliveryMonth 已有 |
| SettlementDate | date | 交割日期 | [注7] 2018-02-01 起官方不再维护此字段, 改用 Fut_ContractMain.DeliveryDate |
| Code | number(10) | 编码 | 官方填充率 0.0%, 无内容 |
| Notes | varchar2(500) | 备注说明 | 官方填充率 0.0%, 几乎全空 |
| UpdateTime | date | 更新时间 | DB 运维字段, 不参与业务 |
| JSID | number(19) | JSID | DB 运维字段 |

## 备注汇总 (官方 [注])

源自 `Fut_DailyQuote` 字典:

- **[注1]** `InnerCode` 与 `Fut_ContractMain.ContractInnerCode` 关联, 得到该期货合约的基础信息 (合约代码 / 期限 / 交割日 / 合约乘数 等)
- **[注2]** `ReportPeriod` 与 `CT_SystemConst.DM` 关联 (LB=1074, DM=5): **5=日**
- **[注3]** `ReportArea` 与 `CT_SystemConst.DM` 关联 (LB=1076, DM=6403): **6403=按交易所品种合约**
- **[注4]** `AdjustMark` 与 `CT_SystemConst.DM` 关联 (LB=1188, DM=2): **2=否 (不复权)**
- **[注5]** `Exchange` 与 `CT_SystemConst.DM` 关联 (LB=1324): 本地导出仅保留 **10=SHFE, 11=INE, 13=DCE, 15=CZCE, 17=GFEX** 五个国内商品期货交易所
- **[注6]** `OptionCode` 与 `CT_Product.ProductCode` 关联 (ProductCategory=326), 取 ProductName 作品种中文名. 完整品种枚举可查 `cn_cm_fut_variety/README.md`
- **[注7]** `SettlementDate` 从 2018-02-01 起不再维护, 请使用 `Fut_ContractMain.DeliveryDate` (即 cn_cm_fut_contract.delivery_date)
- **[注8]** `ContinuumMark` 固定常量: **1=是**, 连续标志=1 取交割日期离当下最近的合约
- **[注9]** `MainContractMark` 固定常量: **1=是**. 同一交易日 + 同一交易所 + 同一品种, 三级优先级判主力:
  1. 持仓量最大
  2. 持仓量相等 → 成交量最大
  3. 成交量也相等 → 交割时间离当下最近
- **[注10]** `Volume` 大商所 2020-01-01 起单边统计, 2019-12-31 及之前双边统计
- **[注11]** `OpenInterest` 大商所 2020-01-01 起单边统计, 2019-12-31 及之前双边统计
- **[注12]** `OpenInterestChange` 大商所 2020-01-01 起单边统计, 2019-12-31 及之前双边统计
- **[注13]** `Turnover` 大商所 2020-01-01 起单边统计, 2019-12-31 及之前双边统计
