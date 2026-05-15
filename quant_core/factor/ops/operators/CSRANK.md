<!-- AQH-OPS-METADATA (D3 算子参数化层, schema 1.0.0) -->
<!-- CSRANK 无可调参数 (纯横截面排序), 仍保留 parameters 节用于声明 "无搜索维度" -->
```yaml
parameters: {}
```

# CSRANK — 横截面分位排名

## 公式

$$\text{CSRANK}(x)_{t,i} = \frac{\text{rank}_t(x_{t,i})}{N_t}$$

其中 $N_t$ 为 t 时刻有效值数量, rank 为升序 1-based。

## 描述

每个交易日的横截面 (跨资产) 分位排名, 输出 [0, 1] 之间。

## 等价 pandas

```python
x.rank(axis=1, pct=True)  # axis=1 表横截面 (列方向)
```

## 边界条件

- 横截面有 NaN: 该资产排名为 NaN, 不参与计数
- 全资产 NaN: 全 NaN
- 资产数 N=1: 该资产排名为 1.0

## 类型签名

```
CSRANK(factor: Factor) -> Factor
```

## 用例

- `CSRANK(close)`: 价格分位
- `CSRANK(volume / MA(volume, 20))`: 成交量异常分位
- 风险控制: 配合 `CSRANK > 0.95` 做异常筛选

## 来源 / 数据飞轮记录

- v0.1 (M1)
