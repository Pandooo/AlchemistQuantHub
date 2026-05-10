# REF — 时间偏移

## 公式

$$\text{REF}(x, n) = x_{t-n}$$

## 描述

将因子时间向前偏移 n 个交易日 (lag n 个 bar)。

## 等价 pandas (供 agent 参考, 非强制实现)

```python
x.shift(n)   # 向前移 n
```

## 边界条件

- `n < 0`: **报错** (用 DELAY 表示向后)
- `n == 0`: 返回原值
- 序列前 n 个值: NaN
- `n > 序列长度`: 全 NaN

## 类型签名

```
REF(factor: Factor, n: int) -> Factor
```

## 用例

- `REF(close, 1)`: 昨日收盘价
- `REF(volume, 5)`: 5 日前成交量
- `(close / REF(close, 20) - 1)`: 20 日动量

## 来源 / 数据飞轮记录

- v0.1 (M0): 初始公式描述
- v?.? (M1+): 当 agent 在因子代码中看到 `.shift(n)` 时自动匹配
