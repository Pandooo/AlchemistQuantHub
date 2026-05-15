<!-- AQH-OPS-METADATA (D3 算子参数化层, schema 1.0.0) -->
```yaml
parameters:
  n:
    type: int
    search_bounds: [5, 10, 20, 60, 120]
    default: 20
    rationale: "5/10 短期反转窗 (-z 取负做反转因子); 20 月度对齐; 60/120 中期波动归一化窗. 短期窗对应反转因子, 长期窗对应趋势归一化."
```

# ZSCORE_TS — 时序 zscore

## 公式

$$\text{ZSCORE\_TS}(x, n)_t = \frac{x_t - \text{MA}(x, n)_t}{\text{STD\_TS}(x, n)_t}$$

## 描述

当前值相对过去 n 日均值的标准化偏离 (用过去 n 日标准差归一化)。

## 等价 pandas

```python
mean_n = x.rolling(window=n, min_periods=n).mean()
std_n = x.rolling(window=n, min_periods=n).std(ddof=1)
zscore = (x - mean_n) / std_n
```

## 边界条件

- `n <= 1`: 报错
- 标准差为 0: 返回 NaN (除零保护)
- 前 `n-1` 个值: NaN

## 类型签名

```
ZSCORE_TS(factor: Factor, n: int) -> Factor
```

## 用例

- `ZSCORE_TS(close, 60)`: 60 日价格偏离度
- 反转: `-ZSCORE_TS(close, 5)` 短期反转因子

## 来源 / 数据飞轮记录

- v0.1 (M1)
