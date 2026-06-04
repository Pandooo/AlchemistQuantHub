---
matrix_schema:
  ann_date_col: date
  biz_date_col: date
  symbol_col: code
  form: OTV
  field_roles:
    ann_date: date
    biz_date: date
    symbol: code
---

# EDB 宏观经济数据缓存

> 导航: [[raw/ifind/README|← 同花顺]] · [[raw/ifind/FIELD_INDEX|字段索引]]

严格按 EDB 指标树 7 个根分类组织，每个分类一个 parquet 文件。

## 文件结构

```
edb_data/
├── china_macro.parquet        M-prefix 中国宏观 (PMI/PPI/Shibor/银行间/社融)
├── interest_rate.parquet      L-prefix 利率走势 (国债/国开债/企债AAA/SHIBOR3M/银行间利率/美债TIPS)
├── global_macro.parquet       G-prefix 全球宏观 (美元指数/全球股指/海外国债/外汇/GSCI)
├── industry_economy.parquet   S-prefix 行业经济 (CRB/南华/商品现货/CFTC/融资融券)
├── world_economy.parquet      W-prefix 世界经济 (暂无)
├── regional_macro.parquet     Q-prefix 区域宏观 (暂无)
└── README.md
```

**禁止创建根分类以外的自定义文件。** 所有指标按 code 前缀归入对应根分类。

## 前缀-分类映射

| 前缀 | 分类 | parquet |
|------|------|---------|
| M | 中国宏观 | china_macro.parquet |
| L | 利率走势 | interest_rate.parquet |
| G | 全球宏观 | global_macro.parquet |
| S | 行业经济 | industry_economy.parquet |
| W | 世界经济 | world_economy.parquet |
| Q | 区域宏观 | regional_macro.parquet |

## 数据格式

所有 parquet 统一列结构 (2026-04-29 迁移后已统一 dtype):

| 列 | 类型 | 说明 |
|----|------|------|
| code | str | EDB 指标代码 (如 L001618296) |
| name | str | 指标中文名 |
| date | datetime64[ns] | 日期 |
| value | float64 | 数值 |
| rtime | str | 发布时间 |

## 按需查询流程

```
1. 搜索指标
   .venv/bin/python3 skills/ifind/scripts/search_edb.py "CPI"

2. 验证分类 (可选)
   .venv/bin/python3 skills/ifind/scripts/locate_edb.py M002826730

3. 添加到 config.yaml 对应根分类组 (必须匹配前缀)
   data_pipeline/sources/ifind/edb/config.yaml

4. 运行管线
   .venv/bin/python3 -m data_pipeline.sources.ifind.edb.cli run --group china_macro
```

## 使用数据

```python
import pandas as pd

df = pd.read_parquet('.cache/ifind/edb_data/interest_rate.parquet')
yield_10y = df[df['code'] == 'L001619604']  # 中债国债10年
```
