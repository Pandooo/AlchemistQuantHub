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

# cn_cs_private_placement — A股定向增发

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源
- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_private_placement(codes, start_date, end_date)`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod

## 用途
记录A股上市公司定向增发（非公开发行）事件，涵盖发行类型、发行进度、发行价格及股份数量等信息，可用于研究定增折价效应、再融资事件驱动策略及股权稀释影响分析。

## 数据概况
- **覆盖范围**: 全A股，21个年份文件
- **分区**: 按年 ({year}.parquet)
- **主键**: `(secu_code, date)`

## 目录结构
```
cn_cs_private_placement/
├── README.md
├── 200x.parquet
├── ...
└── 2026.parquet
```

## 字段定义
| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码（米筐格式，如 "000001.XSHE"） |
| date | datetime64 | 公告日期 |
| issue_type | object | 发行类型（非公开发行/定向增发等） |
| progress | object | 发行进度（预案/董事会通过/股东大会通过/证监会核准/发行完成等） |
| listed_date | object | 增发股份上市日期（字符串日期） |
| issued_shares | float64 | 实际发行股数（股） |
| issue_price | float64 | 发行价格（元/股） |
| csrc_approval_date | object | 证监会核准日期（字符串日期） |

## 主键
`(secu_code, date)` — 同一定增计划的不同进度节点以 `progress` 字段区分，但通常每条记录对应唯一日期。

## 已知限制
- `listed_date` 和 `csrc_approval_date` 为 object 类型，在计划阶段通常为空，需转换后使用
- `issued_shares` 和 `issue_price` 在预案阶段可能为 NaN（仅有预计区间，尚未确定）
- 定增制度在2017年和2020年均经历重大监管调整，前后数据口径存在差异

## 使用示例
```python
import rqdatac
import pandas as pd

rqdatac.init()

# 获取定向增发数据
df = rqdatac.get_private_placement(
    codes=["000001.XSHE", "300750.XSHE"],
    start_date="2017-01-01",
    end_date="2023-12-31"
)

# 读取本地缓存
df = pd.read_parquet(".cache/ricequant/cn_cs_private_placement/2023.parquet")
```
