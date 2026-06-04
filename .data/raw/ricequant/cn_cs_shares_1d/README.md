---
matrix_schema:
  ann_date_col: date
  biz_date_col: date
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: date
    biz_date: date
    symbol: secu_code
---

# cn_cs_shares_1d — A股股本数据

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源
- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_shares()`

## 用途
记录 A 股每日总股本、流通 A 股及自由流通股数量，用于市值计算、因子中性化及流通股加权。

## 数据概况

按年分区，每年一个 parquet 文件:

```
cn_cs_shares_1d/
├── 2005.parquet
├── 2006.parquet
├── ...
└── 2026.parquet
```

共 37 个文件，总计约 310 MB。

## 字段定义
| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码 |
| date | datetime64 | 日期 |
| total | float64 | 总股本（股） |
| circulation_a | float64 | 流通 A 股（股） |
| non_circulation_a | float64 | 非流通 A 股（股） |
| total_a | float64 | A 股总股本（股） |
| preferred_shares | float64 | 优先股股本（股） |
| free_circulation | float64 | 自由流通股（股） |

## 主键
`(secu_code, date)`

## 已知限制
- 覆盖范围：1990～2026，共 37 个年度文件；米筐实际可用值以各字段非空区间为准
- 2026-05-26 起按 RQData 新返回结构落盘，已补齐 `non_circulation_a`、`total_a`、`preferred_shares` 历史列

## 使用示例
```python
import rqdatac
rqdatac.init()

df = rqdatac.get_shares(
    codes=['000001.XSHE', '600000.XSHG'],
    start_date='2020-01-01',
    end_date='2020-12-31',
    fields=['total', 'circulation_a', 'free_circulation']
)
```
