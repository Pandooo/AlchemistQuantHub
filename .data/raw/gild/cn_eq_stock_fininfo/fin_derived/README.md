---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: enddate
  symbol_col: secucode
  form: OTV
  state_semantics: vendor_financial_derived_pit
  missing_semantics: preserve_source_nan_no_fill
  vendor_computed: true
  field_roles:
    ann_date: infopubldate
    biz_date: enddate
    symbol: secucode
---

# fin_derived — A股财务衍生报表数据

## 概述

- **来源**: 聚源 JYDB `LC_FSDerivedData` (公司衍生报表数据_新会计准则(新))
- **导出脚本**: `scripts/gild_export.py --only fin_derived`
- **内容**: 由公司披露的主要会计科目（合并报表）衍生而来的数据，含 FCFF/FCFE/EBIT/EBITDA 等
- **主键**: `(secucode, enddate, bulletintype, accountingstandards, infopubldate)` — 保留 PIT 多版本披露
- **规模**: 366,987 行, 56 列, 37 个年度文件 (1989~2026)
- **SQL 筛选口径**: `SecuCategory=1` + `SecuMarket IN (83, 90)` + `IfAdjusted=2` (未调整原始值)

## 目录结构

```
fin_derived/
├── 1989.parquet
├── 1990.parquet
├── ...
├── 2025.parquet
└── 2026.parquet
```

按 `EXTRACT(YEAR FROM EndDate)` 年份分区。

## 主键说明

- `secucode` + `enddate` 不足以唯一：同一报告期可能有多个披露版本 (不同 `infopubldate`)
- `bulletintype`: 公告类别 (10=年报, 20=半年报, 70=季报)
- `accountingstandards`: 会计准则 (1=新准则)
- `infopubldate`: 信息发布日期 — PIT 对齐的关键字段

## 关键字段

### 主键字段

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| secucode | SecuCode | string | A股代码 (6位数字) |
| secumarket | SecuMarket | int | 83=SH, 90=SZ |
| companycode | CompanyCode | int | 聚源内部公司代码 |
| enddate | EndDate | datetime | 报告截止日期 |
| bulletintype | BulletinType | string | 公告类别 (10/20/70) |
| accountingstandards | AccountingStandards | int | 会计准则 |
| infopubldate | InfoPublDate | datetime | 信息发布日期 |

### 现金流类 (FCFF / FCFE)

| 列名 | 聚源字段 | 说明 |
|------|---------|------|
| fcff | FCFF | 企业自由现金流量(FCFF) (元) |
| fcfe | FCFE | 股权自由现金流量(FCFE) (元) |

**聚源 FCFF 计算口径** (与 Wind 对应的 `AShareFinancialderivative.FCFF` 命名完全一致):
```
FCFF = 息税前利润 × (1 − 有效税率) + 折旧与摊销 − 营运资本增加 − 资本支出
有效税率 = 所得税 / 利润总额  (当所得税和利润总额均 > 0 时)
```

### 盈利能力

EBIT (息税前利润反推) / EBITDA / NetIncomeFromOperating (经营活动净收益) / NetIncFromValueChange (价值变动净收益) / GrossProfit (毛利) 等

### 资本结构

WorkingCaital (营运资本) / NetWorkingCaital (净营运资本) / InterestFreeCLiabilities / InterestFreeNonCL / InterestBearDebt (带息债务) / NetDebt (净债务) / TotalPaidinCapital (全部投入资本) / NetTangibleAssets (有形资产净值) 等

## 已知限制

1. **PIT 多版本**: 同一 (secucode, enddate) 可能有多条记录对应不同披露 (预告/初次/修正)，使用时按 `infopubldate` 过滤 PIT 快照
2. **SQL 已过滤 IfAdjusted=2**: 仅保留未调整的原始值；若需调整后口径需重新导出
3. **列名打错字**: 聚源原表字段 `WorkingCaital` / `NetWorkingCaital` 为官方拼写错误 (少个 'p')，保留原样不修正

## 使用示例

```python
import pandas as pd

# 加载 2023 年报 FCFF (PIT 最新版本)
df = pd.read_parquet('.cache/gild/cn_eq_stock_fininfo/fin_derived/2023.parquet')
annual = df[
    (df['enddate'].dt.month == 12) &
    (df['bulletintype'] == '10')
].sort_values('infopubldate').drop_duplicates(
    subset=['secucode', 'enddate'], keep='last'
)
fcff_2023 = annual[['secucode', 'enddate', 'fcff']]
```

## 配套对比

运行 `scripts/fcff_wind_gild_diff.py` 可与 Wind `AShareFinancialderivative.FCFF` 做差异对比。

## 🔬 科创板数据状态 (2026-04-22)

- 聚源对应表: **LC_STIBDerivedData (2512)**
- 补拉 key: `fin_derived`
- 合并状态: ✅ 已合并 (无 BulletinType)
- 详见 `.cache/gild/cn_eq_stock_fininfo/README.md` + `.cache/gild/README.md` P0 章节

