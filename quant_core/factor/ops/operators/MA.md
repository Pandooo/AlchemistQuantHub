<!-- AQH-OPS-METADATA (D3 算子参数化层, schema 1.0.0) -->
<!-- 由 agent/skills/factor/ops/scripts/build_parameter_index.py 聚合到 catalog.yaml#parameter_index -->
```yaml
parameters:
  n:
    type: int
    search_bounds: [3, 5, 10, 20, 60]
    default: 20
    rationale: "短周期 (3-10) 反映短期均线 + 趋势启动信号; 20 对应月度调仓窗 (常用 baseline); 60 反映季度趋势 + 长期 reference. 超出 60 应在 SPEC 内列明业务理由."
```

# MA — 简单移动平均

## 公式

$$\text{MA}(x, n) = \frac{1}{n} \sum_{i=0}^{n-1} x_{t-i}$$

## 描述

n 日简单移动平均 (Simple Moving Average)。

## 等价 pandas

```python
x.rolling(n).mean()
```

## 等价 numpy (向量化)

```python
np.convolve(x, np.ones(n)/n, mode='valid')   # 长度变化, 不推荐
```

## 边界条件

- `n <= 0`: 报错
- 序列前 n-1 个值: NaN (未达窗口)
- 含 NaN: pandas 默认跳 NaN (可指定 min_periods)

## 类型签名

```
MA(factor: Factor, n: int, min_periods: int | None = None) -> Factor
```

## 用例

- `MA(close, 20)`: 20 日均线
- `MA(volume, 5)`: 5 日均量
- `(close / MA(close, 60) - 1)`: 60 日相对强弱

## 来源 / 数据飞轮记录

- v0.1 (M0): 初始
