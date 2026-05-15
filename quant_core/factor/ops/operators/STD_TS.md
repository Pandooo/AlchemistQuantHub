<!-- AQH-OPS-METADATA (D3 算子参数化层, schema 1.0.0) -->
```yaml
parameters:
  n:
    type: int
    search_bounds: [10, 20, 60, 120, 252]
    default: 60
    rationale: "10/20 短期波动 (流动性紧张窗); 60 季度波动 (一般 baseline); 120/252 中长期波动 (年化窗). n<10 因样本不足 std 不稳, 不建议."
```

# STD_TS — 时序标准差

## 公式

$$\text{STD\_TS}(x, n)_t = \sqrt{\frac{1}{n-1} \sum_{i=0}^{n-1} (x_{t-i} - \bar{x}_{t,n})^2}$$

## 描述

过去 n 个交易日的滚动样本标准差 (横截面每只资产独立计算)。

## 等价 pandas

```python
x.rolling(window=n, min_periods=n).std(ddof=1)
```

## 边界条件

- `n <= 1`: 报错 (样本标准差至少需要 2 个观测)
- 窗口内全 NaN: 返回 NaN
- 序列前 `n-1` 个值: NaN

## 类型签名

```
STD_TS(factor: Factor, n: int) -> Factor
```

## 用例

- `STD_TS(close.pct_change(), 20)`: 20 日波动率 (近似)
- `STD_TS(volume, 60)`: 60 日成交量波动 (流动性稳定性)

## 来源 / 数据飞轮记录

- v0.1 (M1): 初始公式描述
