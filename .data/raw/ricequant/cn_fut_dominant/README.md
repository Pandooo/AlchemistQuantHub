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

# cn_fut_dominant — 期货主力合约映射

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源
- **提供商**: 米筐 RQData
- **API**: `rqdatac.futures.get_dominant(underlying_symbol, start_date, end_date)`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/futures

## 用途
记录各期货品种每个交易日对应的主力合约代码，供主力合约行情拼接、展期收益率计算、持仓对齐等下游任务使用。

## 数据概况
- **覆盖范围**: A 股市场上市全品种期货（27 个品种目录）
- **分区**: 按品种代码（underlying_symbol）分文件，每个品种一个 parquet 文件
- **主键**: `(secu_code, date)`

## 目录结构

```
cn_fut_dominant/
├── IF.parquet        # 沪深300股指期货
├── IC.parquet        # 中证500股指期货
├── IH.parquet        # 上证50股指期货
├── RB.parquet        # 螺纹钢期货
├── ...               # 其余品种
└── README.md
```

共 27 个 parquet 文件，各文件名即品种代码。

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 品种代码，如 `IF`、`RB`（与文件名一致） |
| date | datetime64 | 交易日期 |
| dominant | object | 当日主力合约完整代码，如 `IF2506`、`RB2506` |

## 主键

`(secu_code, date)` — 每个品种每个交易日唯一一条记录。

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是事件/区间型数据。转日频 matrix 时必须按业务生效日做 merge-asof 或区间展开，并保留显式退出/失效状态；禁止用普通 reindex().ffill() 改变事件语义。
- 仅覆盖拉取时可用品种；新上市品种需重新拉取对应文件。
- 主力合约切换规则以米筐定义为准（持仓量最大合约），与部分交易所官方公告的主力合约可能存在微小差异。

## 使用示例

```python
import pandas as pd

df = pd.read_parquet(".cache/ricequant/cn_fut_dominant/IF.parquet")
print(df.dtypes)
# secu_code     object
# date          datetime64[ns]
# dominant      object

# 查询沪深300期货某日主力合约
dominant_code = df.loc[df["date"] == "2025-01-15", "dominant"].iloc[0]
print(dominant_code)  # IF2502
```
