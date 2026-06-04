---
matrix_schema:
  ann_date_col: info_date
  biz_date_col: effective_date
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: info_date
    biz_date: effective_date
    symbol: secu_code
    value: shares_num
  value_col: shares_num
  state_semantics: incentive_plan_event
---

# cn_cs_incentive_plan — A股股权激励计划

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源
- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_incentive_plan(codes, start_date, end_date)`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod

## 用途
记录A股上市公司股权激励计划的公告与实施情况，包括激励方式（股票期权/限制性股票等）、激励价格、授予股数等，可用于分析管理层激励强度对公司经营行为和股价表现的影响。

## 数据概况
- **覆盖范围**: 全A股，22个年份文件
- **分区**: 按年 ({year}.parquet)
- **主键**: `(secu_code, date, info_type)`

## 目录结构
```
cn_cs_incentive_plan/
├── README.md
├── 2003.parquet
├── 2004.parquet
├── ...
└── 2026.parquet
```

## 字段定义
| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码（米筐格式，如 "000001.XSHE"） |
| date | datetime64 | 公告/披露日期 |
| first_info_date | datetime64 | 首次信息披露日期 |
| effective_date | datetime64 | 激励计划生效日期 |
| shares_num | float64 | 激励股票数量（股） |
| incentive_price | float64 | 激励价格（元/股，行权价或授予价） |
| incentive_mode | object | 激励方式（股票期权、限制性股票等） |
| info_type | object | 信息类型（公告类别，如草案、修订、实施等） |
| rice_create_tm | datetime64 | 米筐数据入库时间 |

## 主键
`(secu_code, date, info_type)` — 同一股票同一日期可能有多条不同类型（草案、修订、实施）的激励公告。

## 已知限制
- `incentive_price` 为 NaN 时表示尚未确定行权价（常见于草案阶段）
- 部分早期数据（2003~2006年）覆盖不完整，股权激励制度2006年后才逐步规范化

## 使用示例
```python
import rqdatac
import pandas as pd

rqdatac.init()

# 获取某只股票的股权激励计划
df = rqdatac.get_incentive_plan(
    codes=["000001.XSHE", "600036.XSHG"],
    start_date="2020-01-01",
    end_date="2023-12-31"
)

# 读取本地缓存
df = pd.read_parquet(".cache/ricequant/cn_cs_incentive_plan/2023.parquet")
```
