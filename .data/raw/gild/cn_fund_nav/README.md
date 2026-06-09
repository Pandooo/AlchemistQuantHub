---
matrix_schema:
  ann_date_col: enddate
  biz_date_col: enddate
  symbol_col: fundcode
  form: OTV
  field_roles:
    ann_date: enddate
    biz_date: enddate
    symbol: fundcode
---

# cn_fund_nav — 公募基金每日净值 + 复权因子

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

公募基金日频单位净值/累计净值/增长率, 横向并入分红拆分复权因子 (MF_AdjustingFactor LEFT JOIN), 按年分区.

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | MF_NetValue (table_id=449) LEFT JOIN MF_AdjustingFactor (table_id=451) |
| 导出脚本 | gild_export.py (key=fund_nav) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股公募基金 (SecuCategory=8) |
| 时间 | 1998-04 ~ 至今 (实际有数据 2001+, 早期年份文件为空) |
| 频率 | 日频 (按年分区) |

## 3. 数据组织形式

**OTV (Object x Time x Value)** — 一行 = 一只基金 x 一个净值日 x 多指标横向展开. 复权因子仅除权日有值 (~0.12%), 其余行 NULL.

## 4. 主键与唯一性

业务主键: `(fundcode, enddate)` — 实测零重复.

## 5. 注意事项

1. nvdailygrowthrate 是 ratio 非百分比 (-0.0077 = -0.77%), 不要再除 100
2. nvweeklygrowthrate / discountratio 几乎全空, 不建议作通用因子输入
3. 复权因子稀疏 (0.12%), 消费时需 forward fill 或累乘构造连续复权曲线
4. nv (基金资产净值) 98% 缺失, 多数基金仅定期报告日有值
5. 货币单位混合: QDII 美元份额为美元, 其他为人民币
6. 1990-2000 共 11 个年度文件为空; 2027.parquet 为占位空文件

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | ~3,400 万 (25 个有效年度) |
| 列数 | 13 |
| 2024 年行数 | 5,051,094 |
| 2024 年基金数 | 22,852 |

## 6. 字段定义

> 列名(本地) 为聚源原列名小写化后的 parquet 列名 (Oracle 默认大小写不敏感, gild_export 通过 SQL `AS` 别名稳定到指定大小写, 落盘后由 pandas/parquet 转为全小写)。
> "是否导出" 列说明该官方字段是否通过 `_sql_fund_nav` 进入本地 parquet。

### 6.1 主表 MF_NetValue (16 列, 表 449)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | N | ID | — | ✗ |
| InnerCode | — | number(10) | N | 基金内部编码 | [注1] JOIN SecuMain 用 | ✗ (转 fundcode/fundabbr) |
| InfoPublDate | — | date | Y | 信息发布日期 | — | ✗ |
| InfoSource | — | varchar2(100) | Y | 信息来源 | — | ✗ |
| EndDate | enddate | date | N | 截止日期 (净值日) | — | ✓ |
| NV | nv | number(18,4) | Y | 净资产值 | [注2] 人民币份额:元; 美元份额:美元 | ✓ |
| UnitNV | unitnv | number(20,8) | Y | 单位净值 | [注3] 人民币份额:元; 美元份额:美元 | ✓ |
| AccumulatedUnitNV | accumulatedunitnv | number(20,8) | Y | 单位累计净值 | — | ✓ |
| DailyProfit | dailyprofit | number(20,8) | Y | 每万份基金单位当日收益(元) | 货币基金口径 | ✓ |
| LatestWeeklyYield | latestweeklyyield | number(18,8) | Y | 最近 7 日折算年收益率 | 货币基金口径 | ✓ |
| InvolvedDays | — | number(10) | Y | 涉及天数 | 货币基金口径 | ✗ |
| NVDailyGrowthRate | nvdailygrowthrate | number(18,10) | Y | 开放式基金单位净值日增长率 | ratio 形式 (-0.0077 = -0.77%), **非 %** | ✓ |
| XGRQ | — | date | N | 更新日期 | — | ✗ |
| JSID | — | number(19) | N | JSID | — | ✗ |
| NVWeeklyGrowthRate | nvweeklygrowthrate | number(18,10) | Y | 单位基金净值周增长率 | 官方 value_rate 0.02% (几乎全表空); 实测 2024 全年 100% NaN — 不可消费 | ✓ |
| DiscountRatio | discountratio | number(18,10) | Y | 基金升贴水率 | 官方 value_rate 5.07% (仅上市/封闭式基金有值); 实测 2024 全年 100% NaN | ✓ |

派生列 (`SecuMain` JOIN 产出, 非原表列):

| 派生列 | 来源 | 说明 |
|---|---|---|
| `fundcode` | `SecuMain.SecuCode` | 6 位基金交易代码 (`SecuCategory = 8` 筛公募基金) |
| `fundabbr` | `SecuMain.SecuAbbr` | 基金简称 (中文) |

**导出统计 (主表)**: 官方 16 列 + SecuMain 派生 2 列 = 18 可见字段; 本地导出 **11 列** (`fundcode`/`fundabbr` + 9 个 MF_NetValue 原表列 — 不含 ID/InnerCode/InfoPublDate/InfoSource/InvolvedDays/XGRQ/JSID 共 7 列)。

### 6.2 副表 MF_AdjustingFactor (10 列, 表 451) — LEFT JOIN 接入

JOIN 条件: `nv.InnerCode = adj.InnerCode AND nv.EndDate = adj.ExDiviDate`
LEFT JOIN — 除权日 (`ExDiviDate`) 有值, 其余 ~99.88% 行 (2024 实测) `growthratefactor` / `reinvestratefactor` 为 NULL。

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | N | ID | — | ✗ |
| InnerCode | — | number(10) | N | 基金内部编码 | [注1] JOIN 键 | ✗ |
| ExDiviDate | — | date | N | 除权除息日 | [注4] JOIN 键 (= nv.EndDate) | ✗ (用作 JOIN, 不单独导出) |
| RegDate | — | date | Y | 权益登记日 | [注5] 分红除权: 同 MF_Dividend.权益登记日; 拆分折算除权: 空 | ✗ |
| GrowthRateFactor | growthratefactor | float | Y | 增长率比例复权因子 | [注6] 公式见备注 | ✓ |
| YieldRateFactor | — | float | Y | 收益率比例复权因子 | [注7] 与 GrowthRateFactor 同, 官方**计划废弃**, 建议改用 GrowthRateFactor | ✗ |
| ReinvestDate | — | date | Y | 红利再投资日 | [注8] 优先取 MF_Dividend.红利再投资日, 没有则用发放日 | ✗ |
| ReinvestRateFactor | reinvestratefactor | float | Y | 红利再投资比例复权因子 | [注9] 仅在分红公告存在红利再投资日时计算 | ✓ |
| XGRQ | — | date | N | 更新时间 | — | ✗ |
| JSID | — | number(19) | N | JSID | — | ✗ |

**导出统计 (副表)**: 官方 10 列, 本地导出 **2 列** (`growthratefactor`, `reinvestratefactor`) — 不含 ID/InnerCode/ExDiviDate (JOIN 键, 同 EndDate)/RegDate/YieldRateFactor (官方弃用)/ReinvestDate/XGRQ/JSID 共 8 列。

### 6.3 备注库

下列释义直接来自官方字典 `remark` 字段。

- **[注1] 基金内部编码 (InnerCode)**: 与"证券主表 SecuMain"中的"证券内部编码 (InnerCode)"关联, 得到基金的交易代码、简称等。
- **[注2] 净资产值 (NV)**: 基金为人民币份额时, 货币单位为人民币 (元); 美元份额时, 货币单位为美元。
- **[注3] 单位净值 (UnitNV)**: 基金为人民币份额时, 货币单位为人民币 (元); 美元份额时, 货币单位为美元。
- **[注4] 除权除息日 (ExDiviDate)**: 分红除权 = "公募基金分红"表中"场外除息日"(无则用"除息日", 个别披露的场外除息日与净值实际变动日不同的修正为净值实际变化日); 拆分折算除权 = "公募基金拆分折算"表中"拆分折算日_实际"。
- **[注5] 权益登记日 (RegDate)**: 分红除权 = "公募基金分红"表中"权益登记日"; 拆分折算除权 = 空。
- **[注6] 增长率比例复权因子 (GrowthRateFactor)** = (分红除息日单位净值 + 分红除息日分红金额) ÷ 分红除息日单位净值 × 拆分折算比例。
- **[注7] 收益率比例复权因子 (YieldRateFactor)** = (分红除息日单位净值 + 分红除息日分红金额) ÷ 分红除息日单位净值 × 拆分折算比例 (注: 与增长率比例复权因子相同, **计划废弃中, 建议使用增长率比例复权因子**)。
- **[注8] 红利再投资日 (ReinvestDate)**: 优先取"公募基金分红"表中"红利再投资日", 没有的, 取"发放日"。
- **[注9] 红利再投资比例复权因子 (ReinvestRateFactor)**: 分红公告存在红利再投资日的, 计算当日复权因子 = (红利再投资日单位净值 + 分红) ÷ 红利再投资日单位净值; 不存在红利再投资日的则不计算本次复权因子。
