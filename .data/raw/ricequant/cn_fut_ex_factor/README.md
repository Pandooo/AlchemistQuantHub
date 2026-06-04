---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# cn_fut_ex_factor — 期货复权因子

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

米筐 RQData，调用接口：

```python
rqdatac.futures.get_ex_factor(
    underlying_symbol, start_date, end_date
)
```

## 用途

期货品种在换月（主力合约切换）时产生的价差复权因子，用于将分段的主力合约行情拼接为价格连续的复权序列。可用于趋势策略的收益率计算、回测时避免换月跳空信号、基差序列连续化等。

## 字段定义

| 字段名 | 类型 | 中文说明 |
|--------|------|---------|
| secu_code | object | 合约代码（主键之一） |
| ex_date | datetime64 | 除权日（换月切换日期，主键之一） |
| underlying_symbol | object | 品种代码（如 "RB"、"IF"） |
| ex_factor | float64 | 单次复权因子（当次换月调整系数） |
| ex_end_date | datetime64 | 本复权因子生效截止日 |
| ex_cum_factor | float64 | 累计复权因子（从最早换月累乘） |

## 主键

`(secu_code, ex_date)` — 合约代码 + 除权日联合唯一。

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是事件/区间型数据。转日频 matrix 时必须按业务生效日做 merge-asof 或区间展开，并保留显式退出/失效状态；禁止用普通 reindex().ffill() 改变事件语义。
- 以快照方式存储（`data.parquet`），单文件无分片
- 复权因子的计算口径为前复权（向后调整历史价格），与米筐 `adjust_type='pre'` 对应
- 仅记录发生换月的合约；未发生换月的合约不会出现在此表中
- `ex_cum_factor` 从历史最早换月开始累积，不同数据拉取窗口可能导致基准不同，使用时需注意对齐

## 使用示例

```python
import pandas as pd

df = pd.read_parquet(
    '.cache/ricequant/cn_fut_ex_factor/data.parquet'
)

# 查看螺纹钢所有换月记录
rb_factors = df[df['underlying_symbol'] == 'RB'].sort_values('ex_date')
print(rb_factors[['ex_date', 'ex_factor', 'ex_cum_factor', 'ex_end_date']])
```
