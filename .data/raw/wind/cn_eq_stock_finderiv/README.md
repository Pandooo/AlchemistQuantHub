---
matrix_schema:
  ann_date_col: enddate
  biz_date_col: enddate
  symbol_col: s_info_compcode
  form: OTV
  field_roles:
    ann_date: enddate
    biz_date: enddate
    symbol: s_info_compcode
---

# cn_eq_stock_finderiv — A股财务衍生指标

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]]

## 概述

- **来源**: Wind 金融终端 Oracle 落地库，表 `AShareFinancialderivative`
- **导出脚本**: `scripts/wind_export.py --only fin_derivative`
- **内容**: Wind 基于三大报表计算的衍生财务指标，覆盖每股指标、盈利能力、偿债能力、资本结构、现金流、同比增速 等
- **主键**: `(s_info_compcode, begindate, enddate, statement_type, report_type)` — 物理主键为 OBJECT_ID，语义主键为 Wind 公司ID + 区间 + 报表类型
- **规模**: 292,769 行, 125 列, 37 个年度文件 (1990~2026)
- **关键字段**: **FCFF** (企业自由现金流量, 有值率 98%)、**FCFE** (股权自由现金流量)、EBIT、EBITDA、工作资本、净营运资本、各类财务比率

## 目录结构

```
cn_eq_stock_finderiv/
├── 1990.parquet
├── 1991.parquet
├── ...
├── 2025.parquet
└── 2026.parquet
```

按 `SUBSTR(enddate, 1, 4)` 年份分区。

## 主键说明

- Wind 物理主键为 `OBJECT_ID` (单列)，但语义唯一键需四元组区分报告期、区间长度、报表类型
- `interval_length` 区分报告类型: 3=一季报, 6=中报, 9=三季报, 12=年报 (或滚动 12 月)
- `statement_type` 为中文值: '合并报表' / '母公司报表' / '合并报表(更正前)' 等
- `report_type` 为中文值: '年报' / '中报' / '一季报' / '三季报'

## 关键字段

### 主键字段

| 列名 | Wind 字段 | 类型 | 说明 |
|------|----------|------|------|
| s_info_compcode | S_INFO_COMPCODE | string | Wind 内部公司ID (非 WindCode) |
| begindate | BEGINDATE | string | 区间起始日期 (VARCHAR8 YYYYMMDD) |
| enddate | ENDDATE | string | 区间截止日期 (VARCHAR8 YYYYMMDD) |
| interval_length | INTERVAL_LENGTH | float64 | 区间长度(月), 3/6/9/12 |
| fiscalyear | FISCALYEAR | string | 会计年度 (Wind判定) |
| report_type | REPORT_TYPE | string | 报告类型 (年报/中报/...) |
| statement_type | STATEMENT_TYPE | string | 报表类型 (合并报表/母公司报表/...) |

### 现金流类 (FCFF / FCFE)

| 列名 | Wind 字段 | 说明 | 有值率 |
|------|----------|------|--------|
| fcff | FCFF | 企业自由现金流量(元) | 98% |
| fcfe | FCFE | 股权自由现金流量(元) | 98% |
| fcffps | FCFFPS | 每股企业自由现金流量(元) | 86% |
| fcfeps | FCFEPS | 每股股东自由现金流量(元) | 86% |

### 盈利能力

EBIT / EBITDA / OPPROFIT1 (营业利润含价值变动) / OPERATEINCOME (经营活动净收益) / S_STM_IS (折旧与摊销) / NETPROFITMARGIN / GROSSPROFITMARGIN / ROE / ROA / ROIC 等

### 资本结构

TANGIBLEASSET (有形资产) / WORKINGCAPITAL (营运资金) / NETWORKINGCAPITAL (营运流动资本) / INVESTCAPITAL (全部投入资本) / INTERESTDEBT (带息债务) / NETDEBT (净债务) / DEBTTOASSETS (资产负债率) 等

### 同比增速

YOY_TR (营业总收入同比) / YOY_OR (营业收入同比) / YOYOP (营业利润同比) / YOYNETPROFIT (净利润同比) / YOYEPS_BASIC (基本每股收益同比) 等

> 完整 125 列字段定义见 Wind PDF 数据字典 `.source/Wind数据字典/AShareFinancialderivative_数据字典.pdf`

## 已知限制

1. **无 wind_code**: 此表仅有 `s_info_compcode`，需 JOIN `AShareDescription` (stock_basic) 获取 wind_code 映射
2. **修正财报合并**: Wind 将修正财报直接覆盖历史，失去 PIT 留痕。个股级对齐验证应以 gild `cn_eq_stock_fininfo/fin_derived/` (LC_FSDerivedData, 保留 infopubldate) 为 PIT 基准
3. **interval_length=12 非专指年报**: 可能含滚动 12 月口径，需配合 `report_type='年报'` 过滤

## 使用示例

```python
import pandas as pd

# 加载 2023 年报 FCFF
df = pd.read_parquet('.cache/wind/cn_eq_stock_finderiv/2023.parquet')
annual = df[
    (df['interval_length'] == 12) &
    (df['statement_type'] == '合并报表') &
    (df['report_type'] == '年报')
]
fcff_2023 = annual[['s_info_compcode', 'enddate', 'fcff']]
```

## 配套对比

运行 `scripts/fcff_wind_gild_diff.py` 可与聚源 `LC_FSDerivedData.FCFF` 做差异对比。
