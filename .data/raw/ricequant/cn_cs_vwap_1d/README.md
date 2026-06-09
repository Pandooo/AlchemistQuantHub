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

# cn_cs_vwap_1d — A股成交量加权平均价

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **提供商**: 米筐 RQData
- **拉取 API**: `rqdatac.get_vwap(codes, start_date, end_date)`
- **覆盖范围**: A股全市场
- **时间跨度**: 2000-01-04 ~ 2026-05-25（按 RQData `get_vwap` 可得全量历史；2026-05-26 修复增量标准化后重拉 2026 分区）

## 用途

提供每日成交量加权平均价（VWAP），常用于：

- 构建 VWAP 偏离因子（价格相对 VWAP 的偏离度）
- 作为成交基准价格，替代收盘价做更稳健的量价因子
- 与 quote 数据结合用于执行成本估算

## 数据概况

按年分区，每年一个 parquet 文件:

```
cn_cs_vwap_1d/
├── 2000.parquet
├── 2001.parquet
├── ...
└── 2026.parquet
```

共 27 个文件，总计 17,236,875 行；体积以本地 raw 分区为准。

## 字段定义

| 字段名 | 类型 | 说明 |
|--------|------|------|
| secu_code | object | 证券代码（如 `000001.XSHE`） |
| date | datetime64 | 交易日期 |
| vwap | float64 | 成交量加权平均价（元） |

## 主键

`(secu_code, date)`

## 已知限制

- 停牌日无记录（非填充，直接缺行）
- 部分次新股上市初期数据可能缺失
- VWAP 为全天汇总值，不含分时 VWAP

## 使用示例

```python
import rqdatac
rqdatac.init()

df = rqdatac.get_vwap(
    codes=["000001.XSHE", "600000.XSHG"],
    start_date="2023-01-01",
    end_date="2023-12-31",
)
# df: MultiIndex (secu_code, date) → vwap
```
