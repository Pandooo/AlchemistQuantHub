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

# cn_cs_dividend_amount — A 股分红金额

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明

- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_dividend_amount()`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod#分红金额
- **接入方式**: `skills/ricequant/` skill 自动取数 → 按年落盘 parquet（按 `info_date` 归年）
- **用途**: 记录 A 股上市公司各季度分红金额及披露进程（预案 → 决案 → 方案实施），适用于股息因子构建、股利政策分析、分红事件驱动策略等场景。

## 目录结构

按年分区，每年一个 parquet 文件（按公告日期 `info_date` 归档）：

```
cn_cs_dividend_amount/
├── 2005.parquet
├── 2006.parquet
├── ...
├── 2025.parquet
├── 2026.parquet
└── README.md
```

- **覆盖范围**: 2005 ~ 2026
- **总行数**: 138,706
- **文件数量**: 22 个

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码（000001.SZ 格式） |
| quarter | object | 报告期，格式 `{year}q{n}`，如 `2024q2` 表示 2024 年中报 |
| event_procedure | object | 分红进程，枚举值：`预案`（董事会方案）/ `决案`（股东大会通过）/ `方案实施`（实际派息） |
| info_date | datetime64[ns] | 公告日期（本条记录对应的信息披露日） |
| amount | float64 | 分红总金额（元，含税） |
| rice_create_tm | datetime64[ns] | 米筐数据入库时间（数据管道参考字段，非业务字段） |

## 主键

`(secu_code, quarter, event_procedure)` — 同一公司同一季度同一进程唯一一行。

> 注意：同一 `(secu_code, quarter)` 通常存在 2～3 行（预案 → 决案 → 方案实施），使用时需按业务语义选择对应的 `event_procedure`。

## 已知限制

- **含税金额**: `amount` 为分红总金额（含个人所得税），实际到手金额需扣除 10% 个税（自然人持有）
- **不含回购**: 本数据集仅含现金分红，不包含股票回购、配股、送转股等非现金分配
- **预案可能调整**: `预案` 阶段金额可能与最终 `方案实施` 金额存在差异，以 `方案实施` 为准
- **少数公司缺早期数据**: 2005 年前上市的老股票，早期分红记录可能不完整
- **配额限制**: 米筐 RQData 每日流量配额 1 GB，历史全量初始化需多日分批完成

## 使用示例

```python
import pandas as pd
import os

# 读取单年数据（以方案实施为准）
df = pd.read_parquet('.cache/ricequant/cn_cs_dividend_amount/2024.parquet')
actual = df[df['event_procedure'] == '方案实施']
print(actual[['secu_code', 'quarter', 'info_date', 'amount']].head(10))

# 读取全量数据，统计某股票历年分红
base = '.cache/ricequant/cn_cs_dividend_amount'
all_dfs = [pd.read_parquet(f'{base}/{f}') for f in sorted(os.listdir(base)) if f.endswith('.parquet')]
full = pd.concat(all_dfs, ignore_index=True)

# 过滤到"方案实施"，按年度分组
full_actual = full[full['event_procedure'] == '方案实施'].copy()
full_actual['year'] = full_actual['info_date'].dt.year
annual = full_actual.groupby(['secu_code', 'year'])['amount'].sum().reset_index()
print(annual[annual['secu_code'] == '000001.SZ'])
```
