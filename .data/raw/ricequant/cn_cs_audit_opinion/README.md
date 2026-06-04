---
matrix_schema:
  ann_date_col: info_date
  biz_date_col: quarter
  symbol_col: secu_code
  form: OTV
  biz_date_is_quarter: true
  field_roles:
    ann_date: info_date
    biz_date: quarter
    symbol: secu_code
---

# cn_cs_audit_opinion — A股审计意见

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明

- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_audit_opinion()`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod
- **用途**: 记录 A 股上市公司各期财务报告的审计意见类型，可用于识别审计风险、筛选"非标意见"公司、构建财务风险因子、以及监管异常事件研究。
- **接入方式**: `skills/ricequant/` skill 自动取数 → 按年落盘 parquet

## 数据概况

- **覆盖范围**: 2005-01 ~ 2025-12
- **总行数**: 297,148
- **总大小**: 约 25 MB
- **分区**: 按年 ({year}.parquet)，共 21 个文件

## 目录结构

按年分区，每年一个 parquet 文件：

```
cn_cs_audit_opinion/
├── 2005.parquet
├── 2006.parquet
├── ...
├── 2024.parquet
├── 2025.parquet
└── README.md
```

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码 (000001.SZ 格式) |
| quarter | object | 报告期，格式为 "{year}q{n}"，如 "2024q4" 表示 2024 年年报，"2024q1" 表示一季报 |
| audit_agency | object | 审计机构名称（如"安永华明会计师事务所(特殊普通合伙)"）；季报/半年报通常为 None |
| info_date | datetime64[ns] | 报告披露日期（公告日） |
| type | object | 报告类型，"financial_statements" 表示财务报表 |
| opinion_type | object | 审计意见类型（详见下方说明） |

### opinion_type 取值说明

| 取值 | 含义 |
|------|------|
| unqualified | 标准无保留意见（标准审计意见，最常见） |
| unqualified_with_explanatory | 带强调事项段的无保留意见 |
| qualified | 保留意见（存在局部重大错报风险） |
| adverse | 否定意见（财务报表整体不实） |
| disclaimer | 无法表示意见（审计师无法获取足够证据） |
| unaudited | 未经审计（季报/半年报适用） |

## 主键

`(secu_code, quarter)` — 每家公司每个报告期的审计意见唯一一行。

## 已知限制

- **季报无审计**: 一季报和三季报通常不经过审计，`opinion_type` 为 "unaudited"，`audit_agency` 为 None
- **半年报审计可选**: 半年报（q2）部分公司进行审核而非完整审计，意见类型可能有所不同
- **披露时滞**: `info_date` 为实际披露日，通常年报在次年 4 月底前、半年报在 8 月底前披露
- **配额限制**: 米筐 RQData 每日流量配额 1 GB

## 使用示例

```python
import pandas as pd

# 读取某年审计意见数据
df = pd.read_parquet('.cache/ricequant/cn_cs_audit_opinion/2025.parquet')

# 筛选非标准审计意见（风险信号）
non_standard = df[~df['opinion_type'].isin(['unqualified', 'unaudited'])]
print(f"非标审计意见数量: {len(non_standard)}")
print(non_standard[['secu_code', 'quarter', 'opinion_type', 'audit_agency', 'info_date']])

# 统计历年非标意见比例
all_annual = pd.concat([
    pd.read_parquet(f'.cache/ricequant/cn_cs_audit_opinion/{y}.parquet')
    for y in range(2015, 2026)
])
annual_q4 = all_annual[all_annual['quarter'].str.endswith('q4')]
non_std_ratio = (
    annual_q4.groupby(annual_q4['info_date'].dt.year)['opinion_type']
    .apply(lambda x: (x != 'unqualified').mean())
)
print(non_std_ratio)
```
